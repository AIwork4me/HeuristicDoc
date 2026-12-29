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


def request(log, t, tokens=20, hit=False, mtmd=True):
    log.append(f"{ts(t)} I srv    operator(): chat format: peg-native")
    log.append(f"{ts(t)} I slot launch_slot_: id  0 | task -1 | sampler params: ")
    log.append(f"{ts(t)} I slot launch_slot_: id  0 | task 7 | processing task, is_child = 0")
    if hit:
        log.append(f"{ts(t)} W slot   operator(): id  0 | task 7 | need to evaluate at least 1 token for each active slot (n_past = 173, task.n_tokens() = 173)")
        log.append(f"{ts(t)} W slot   operator(): id  0 | task 7 | n_past was set to 173")
    if mtmd:
        log.append(f"{ts(t)} I slot process_mtmd: id  0 | task 7 | encoding mtmd batch from idx = 0, n_chunks = 1")
        log.append(f"{ts(t)} I decoding image batch 1/1, n_tokens_batch = 196")
        log.append(f"{ts(t)} I image decoded (batch 1/1) in 12 ms")
    log.append(f"{ts(t + 0.1)} I slot print_timing: id  0 | task 7 | prompt eval time =    100.0 ms /   196 tokens (    0.5 ms per token, 1900.0 tokens per second)")
    log.append(f"{ts(t + 0.3)} I slot print_timing: id  0 | task 7 |        eval time =    300.0 ms /    {tokens} tokens (   15.0 ms per token,   66.0 tokens per second)")
    log.append(f"{ts(t + 0.3)} I slot print_timing: id  0 | task 7 |       total time =    400.0 ms /    {tokens} tokens")
    log.append(f"{ts(t + 0.3)} I slot      release: id  0 | task 7 | stop processing: n_tokens = {tokens}, truncated = 0")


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
            for attempt, id_task in enumerate((89415, 89419, 89423)):
                request(log, 10 + attempt, mtmd=(attempt == 0), hit=(attempt > 0))
                failure(log, 10.3 + attempt, id_task)
            request(log, 20, hit=True, mtmd=False)       # a genuine duplicate prompt: served from cache
            request(log, 21)                              # normal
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
