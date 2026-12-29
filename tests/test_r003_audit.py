"""R003 audit tests on a synthetic llama.cpp-style server log (no real log content)."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.r003 import audit as au


def ts(sec):
    m = int(sec // 60)
    s = sec - m * 60
    whole = int(s)
    ms = int((s - whole) * 1000)
    us = int(((s - whole) * 1000 - ms) * 1000)
    return f"{m:02d}.{whole:02d}.{ms:03d}.{us:03d}"


_TASK = [0]


def request(log, t, tokens=20, hit=False, mtmd=True, n_tokens=173, id_task=None, release_first=True):
    """One llama.cpp request in the real line order."""
    id_task = id_task if id_task is not None else _TASK[0] + 7
    _TASK[0] = id_task
    log.append(f"{ts(t)} I srv    operator(): chat format: peg-native")
    log.append(f"{ts(t)} I slot get_availabl: id  0 | task -1 | selected slot by LRU, t_last = 1")
    log.append(f"{ts(t)} I slot launch_slot_: id  0 | task -1 | sampler params: ")
    log.append(f"{ts(t)} I slot launch_slot_: id  0 | task {id_task} | processing task, is_child = 0")
    log.append(f"{ts(t)} I slot   operator(): id  0 | task {id_task} | new prompt, n_ctx_slot = 16384, n_keep = 0, task.n_tokens = {n_tokens}")
    if hit:
        # the server keeps n_tokens / (n_tokens + generated - 1) of the stored prompt, which reveals the generated length
        f_keep = round(n_tokens / (n_tokens + tokens - 1), 3)
        log.append(f"{ts(t)} I srv   load:  - found better prompt with f_keep = {f_keep}, sim = 1.000")
        log.append(f"{ts(t)} W slot   operator(): id  0 | task {id_task} | need to evaluate at least 1 token for each active slot (n_past = {n_tokens}, task.n_tokens() = {n_tokens})")
        log.append(f"{ts(t)} W slot   operator(): id  0 | task {id_task} | n_past was set to {n_tokens - 1}")
        log.append(f"{ts(t)} I slot   operator(): id  0 | task {id_task} | cached n_tokens = {n_tokens - 1}, memory_seq_rm [41, end)")
    if mtmd:
        log.append(f"{ts(t)} I slot process_mtmd: id  0 | task {id_task} | encoding mtmd batch from idx = 0, n_chunks = 1")
        log.append(f"{ts(t)} I decoding image batch 1/1, n_tokens_batch = 196")
        log.append(f"{ts(t)} I image decoded (batch 1/1) in 12 ms")
    pe = "1.0 ms /     1 tokens" if hit else "100.0 ms /   196 tokens"
    log.append(f"{ts(t + 0.1)} I slot print_timing: id  0 | task {id_task} | prompt eval time =    {pe} (    0.5 ms per token, 1900.0 tokens per second)")
    log.append(f"{ts(t + 0.3)} I slot print_timing: id  0 | task {id_task} |        eval time =      300.0 ms /   {tokens} tokens (   15.0 ms per token,    66.0 tokens per second)")
    log.append(f"{ts(t + 0.3)} I slot print_timing: id  0 | task {id_task} |       total time =      400.0 ms /   {tokens} tokens")
    if release_first:
        log.append(f"{ts(t + 0.3)} I slot      release: id  0 | task {id_task} | stop processing: n_tokens = {tokens}, truncated = 0")
    return id_task


def failure(log, t, id_task):
    log.append(f"{ts(t)} W srv          stop: cancel task, id_task = {id_task}")
    log.append(f'{ts(t)} W srv    operator(): got exception: {{"error":{{"code":500,"message":"The model produced output that does not match the expected peg-native format","type":"server_error"}}}}')


class StreamAuditTests(unittest.TestCase):
    def test_counts_hits_and_exception_episodes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "server.log"
            log = [f"{ts(0.01)} I srv init: running without SSL", f"{ts(0.02)} I cmn  common_param: device_info:"]
            for k in range(5):
                request(log, 1 + k)
                log.append(f"{ts(1 + k)} W srv        update:  - cache size limit reached, removing oldest entry (size = 1.0 MiB)")
                log.append(f"{ts(1 + k)} I srv        update:    - prompt 0000016AE39ED320:     196 tokens, checkpoints:  0,     3.4 MiB")
            # episode 1: fail, retry (cache hit), fail, retry (hit), fail  → 3 attempts, 2 hits after exceptions
            _TASK[0] = 0
            for attempt, id_task in enumerate((89415, 89419, 89423)):
                request(log, 10 + attempt, mtmd=(attempt == 0), hit=(attempt > 0), n_tokens=187, id_task=id_task,
                        release_first=(attempt < 2))
                failure(log, 10.3 + attempt, id_task)
                if attempt == 2:                          # the real log: the last release line follows the exception
                    log.append(f"{ts(10.62)} I slot      release: id  0 | task {id_task} | stop processing: n_tokens = 20, truncated = 0")
            request(log, 20, hit=True, mtmd=False, id_task=90001)       # a genuine duplicate prompt: served from cache
            request(log, 21, id_task=90002)                              # normal
            path.write_text("\n".join(log) + "\n", encoding="utf8")
            r = au.stream_audit(path)
        self.assertEqual(r["request_starts"], 5 + 3 + 2)
        self.assertEqual(r["releases"], 5 + 3 + 2)
        self.assertEqual(r["image_encoded_requests"], 5 + 1 + 1)
        self.assertEqual(r["full_cache_hits"], 2 + 1)
        self.assertEqual(r["requests_minus_image_encoded"], 10 - 7)
        self.assertEqual(r["full_cache_hits_after_exception_within_5s"], 2)
        self.assertEqual(r["full_cache_hits_not_preceded_by_exception"], 1)
        self.assertEqual(r["server_exceptions"], 3)
        self.assertEqual(r["server_exception_code_500"], 3)
        self.assertEqual(r["cancels"], 3)
        self.assertEqual(len(r["exception_episodes"]), 1)
        ep = r["exception_episodes"][0]
        self.assertEqual(ep["attempts"], 3)
        self.assertEqual(ep["id_tasks"], [89415, 89419, 89423])
        self.assertEqual(r["exception_task_id_gaps"], [[4, 4]])
        self.assertEqual(r["timing_peval"], 10)
        self.assertEqual(r["timing_eval"], 10)           # prompt-eval lines are not double counted
        self.assertEqual(r["timing_total"], 10)
        self.assertEqual(r["cache_evictions"], 5)
        self.assertEqual(r["truncated_releases"], 0)
        self.assertEqual(r["generated_tokens"], 10 * 20)

    def test_ledger_pairs_every_hit_with_a_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "server.log"
            log = [f"{ts(0.01)} I srv init: running without SSL"]
            _TASK[0] = 0
            request(log, 1, tokens=20, n_tokens=173, id_task=100)                 # 1: encoded, 173 prompt tokens, 20 generated
            request(log, 2, tokens=20, n_tokens=181, id_task=101)                 # 2: encoded, other prompt length
            request(log, 3, tokens=20, n_tokens=173, hit=True, mtmd=False, id_task=102)   # 3: repeat of 1
            request(log, 4, tokens=5, n_tokens=173, id_task=103)                  # 4: encoded, same length, other generated length
            request(log, 5, tokens=20, n_tokens=173, hit=True, mtmd=False, id_task=104)   # 5: repeat of 1 again
            request(log, 6, tokens=5, n_tokens=187, id_task=89415)                # 6: the failing request
            log.append(f"{ts(6.3)} W common_chat_peg_parse: unparsed peg-native output: \ufffd")
            log.append(f"{ts(6.3)} W srv          stop: cancel task, id_task = 89415")
            log.append(f'{ts(6.3)} W srv    operator(): got exception: {{"error":{{"code":500,"message":"x","type":"server_error"}}}}')
            request(log, 7, tokens=5, n_tokens=187, hit=True, mtmd=False, id_task=89419, release_first=False)   # 7: the retry
            log.append(f"{ts(7.3)} W srv          stop: cancel task, id_task = 89419")
            log.append(f'{ts(7.3)} W srv    operator(): got exception: {{"error":{{"code":500,"message":"x","type":"server_error"}}}}')
            log.append(f"{ts(7.31)} I slot      release: id  0 | task 89419 | stop processing: n_tokens = 5, truncated = 0")
            path.write_text("\n".join(log) + "\n", encoding="utf8")
            r = au.stream_audit(path)
        rows = r["cache_hits"]["rows"]
        self.assertEqual([x["kind"] for x in rows], ["repeat_after_release", "repeat_after_release", "retry_after_exception"])
        self.assertEqual([x["candidates"] for x in rows], [1, 1, 1])        # the generated length separates 1 from 4
        self.assertEqual([x["match_ordinal"] for x in rows], [1, 1, 6])       # 4 has the same length but another generated length
        self.assertEqual(rows[0]["implied_generated"], 20)
        self.assertEqual(rows[0]["n_past"], 173)
        self.assertEqual(rows[2]["prev_outcome"], "exception")
        self.assertEqual(rows[2]["d_lines"], 4)
        self.assertTrue(rows[2]["prev_unparsed_output"])
        self.assertEqual(r["hit_without_image_then_released"], 3)            # a release after the exception still counts
        s = r["cache_hits"]["summary"]
        self.assertEqual((s["retry_after_exception"], s["repeat_after_release"], s["unexplained"]), (1, 2, 0))
        self.assertEqual(s["hits_n_past_eq_n_tokens"], 3)
        self.assertEqual(s["repeats_unique_candidate"], 2)
        ep = r["cache_hits"]["exception_episodes"][0]
        self.assertEqual((ep["attempts"], ep["image_encodings"], ep["cache_hits"]), (2, 1, 1))
        self.assertEqual(r["ledger"], {"requests": 7, "without_id_task": 0, "without_end": 0})
        self.assertEqual(r["first_ts_s"], 0.01)

    def test_place_hits_uses_page_windows(self):
        rows = [{"hit_ordinal": 2, "match_ordinal": 1}, {"hit_ordinal": 3, "match_ordinal": 2},
                {"hit_ordinal": 4, "match_ordinal": 1}]
        starts = [1.1, 3.0, 3.2, 9.0]                                       # request 4 falls into a gap
        windows = [[0.9, 1.5], [2.9, 3.5]]
        au.place_hits(rows, windows, starts)
        self.assertEqual([x["page_index"] for x in rows], [1, 1, None])
        self.assertEqual([x["match_page_index"] for x in rows], [0, 1, 0])
        self.assertEqual([x["match_same_page"] for x in rows], [False, True, None])

    def test_attribution_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            path = tmp / "server.log"
            log = []
            for k in range(2):                            # warmup prefix: two requests
                request(log, 0.5 + k)
            for k in range(3):                            # three formal pages, one request each
                request(log, 3 + k)
            (tmp / "warmup").mkdir()
            (tmp / "warmup" / "01.json").write_text(json.dumps({"res": {"parsing_res_list": [
                {"block_label": "text", "block_content": "x"}, {"block_label": "text", "block_content": "y"},
                {"block_label": "image", "block_content": ""}]}}))
            path.write_text("\n".join(log) + "\n", encoding="utf8")
            rows = [{"ms": 1200.0, "error": None}, {"ms": 1200.0, "error": "RuntimeError"}, {"ms": 1200.0, "error": None}]
            run = {"timing": {"elapsed_s": 3.7}}
            r = au.attribute(path, rows, run, tmp / "warmup")
        self.assertEqual(r["warmup_requests_expected"], 2)
        self.assertEqual(r["warmup_requests_observed"], 2)
        self.assertEqual(r["request_starts"], 5)
        self.assertEqual(r["attributed"] + r["unattributed_before"] + r["unattributed_after"] + r["unattributed_in_gaps"], r["request_starts"])
        self.assertEqual(r["attributed"], 3)
        self.assertEqual([p["requests"] for p in r["failed_pages"]], [1])     # the failing page still made its request
        self.assertEqual(r["failed_pages"][0]["exceptions_in_window"], 0)      # no server-side error was logged
        self.assertIn("failed_pages", r)


if __name__ == "__main__":
    unittest.main()
