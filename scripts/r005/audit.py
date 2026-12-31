"""R005 · second-submission audit — read-only recomputation from the records already on disk.

The three questions of the 2026-12-31 review, answered from the saved artefacts only:

A  **fixed-denominator header-binding audit.** The SAME ground-truth body cells are labelled for
   P0 and for P2 (正确 / 错绑 / 未对齐 / 证据不足), giving a P0×P2 migration matrix whose cells sum
   to the common GT count. The frozen judge's own per-row monotone text matching is reused, with
   these conventions (stated in the output):
     - identity of a GT cell = (source id, variant, GT logical row, GT anchor column) with the full
       GT header path of that column; a colspan>1 body cell is one cell at its first (leaf) column;
     - a GT cell whose normalised text occurs more than once in its own GT body row cannot be
       attributed by text identity alone → labelled 证据不足 and excluded from the pairing on BOTH
       sides (it never migrates);
     - remaining GT cells pair with the predicted row's cells by the judge's monotone LCS on equal
       normalised text in the SAME row index (no positional or score-based optimal matching);
     - a paired cell is 正确 when the predicted header path at the paired column equals the GT path
       of its own column, else 错绑; an unpaired GT cell is 未对齐;
     - predicted cells not consumed by the pairing are counted separately as 额外预测格 (they are
       not GT cells and stay outside the matrix).

B  **what the abstentions actually returned.** For every record the frozen P2 flagged as abstain,
   the algorithm input (the split's input OTSL) and the final output OTSL are compared as raw
   bytes, as canonical grids (anchors) and as text multisets, and classified:
   无须修改 (raw equal) / 仅序列化变化 (raw differ, canonical equal) / 已修改后停止（放弃前已有
   步骤改动网格，返回的是部分修改） / 最终回退原样 (actions show a modification but the output
   equals the input — the code has no rollback, expected 0) / 不可判断. The six records that are
   BOTH abstained and wrong→other-wrong are itemised; the multiline template's non-abstaining
   records are checked against the "一律放弃" wording.

C  **the two final evaluations paired by id.** Images (recorded sha256), manifests, GT
   fingerprints, the OTSL the algorithm actually read, faults/params and the algorithm/judge
   versions are compared; P0 and P2 migrations between the two evaluations are grouped by
   无故障 / 注入未生效 / 注入生效; the two 84-repair sets are intersected; the abstention delta is
   explained; dev/challenge encoding version is evidenced from the records themselves; the
   template-family / generation-mechanism intersection of the three sets is listed; the timing /
   memory figures are restated with their measurement boundaries.

Nothing here re-runs an algorithm, regenerates a dataset, reads an image or calls a model. It
reads runs/r005/** and git, and writes one aggregate JSON (desensitised: counts and small
synthetic snippets only).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
from collections import Counter
from pathlib import Path

from scripts.r005 import judge as J, otsl

ROOT = Path(__file__).resolve().parents[2]

LABEL_CN = {"correct": "正确", "misbound": "错绑", "unaligned": "未对齐", "ambiguous": "证据不足"}

UNIT_RE = re.compile(r"^\s*[−\-+]?[\d][\d,]*(?:\.\d+)?\s*(?:%|元|kg|mm|m|L|kWh|mg|t|件|套|台|m²|m³|g/cm³|MPa|h)\s*$")
# amount = a numeric cell with a thousands separator (the money-like magnitudes in these tables)


def _git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf8").strip()


def _j(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _dense(text):
    p = otsl.from_otsl(text)
    return J.dense_from_grid(p["grid"])


def _anchor_texts(text):
    """Multiset of normalised anchor texts of an OTSL string (the algorithm's text units)."""
    M = _dense(text)
    out, seen = Counter(), set()
    for row in M:
        for cell in row:
            if cell is None or id(cell) in seen:
                continue
            seen.add(id(cell))
            t = J._norm(cell.get("text", ""))
            if t:
                out[t] += 1
    return out


def kind_of(t):
    """Content classes of a normalised cell text (a cell may carry several). 'signed' uses the
    frozen judge's own SIGNED key-field pattern, so the audit's key cells match its口径."""
    out = []
    if J.NUMERIC.match(t):
        out.append("numeric")
    if UNIT_RE.match(t):
        out.append("unit")
    if J.SIGNED.search(t) or t.startswith("+"):
        out.append("signed")
    if "numeric" in out and "," in t:
        out.append("amount")
    return out


# ---------------------------------------------------------------------------------------------
# A · fixed-denominator binding audit
# ---------------------------------------------------------------------------------------------

def label_sample(M_pred, M_gt, n_header, gt_paths):
    """({(row, col): label}, extra_pred_cells) for one sample against the common GT cells."""
    labels, extras = {}, 0
    for r in range(n_header, len(M_gt)):
        g = J._row_cells(M_gt, r, n_header)                    # [(col, norm_text)] anchors, non-empty
        if not g:
            continue
        cnt = Counter(t for _, t in g)
        amb = [c for c, t in g if cnt[t] > 1]
        amb_texts = {t for t, n in cnt.items() if n > 1}
        rest = [(c, t) for c, t in g if cnt[t] == 1]
        p = J._row_cells(M_pred, r, n_header)
        pairs = J._lcs_pairs([t for _, t in rest], [t for _, t in p])
        paired_pred = {j for _, j in pairs}
        # predictions carrying the row's ambiguous text are ambiguity-bound, not "extra"
        amb_bound = {j for j, t in enumerate((x for _, x in p)) if t in amb_texts} - paired_pred
        extras += len(p) - len(paired_pred) - len(amb_bound)
        for i, j in pairs:
            gc, pc = rest[i][0], p[j][0]
            gt_path = tuple(J._norm(x) for x in gt_paths[gc]) if gc < len(gt_paths) else J.header_path(M_gt, n_header, gc, r)
            labels[(r, gc)] = "correct" if J.header_path(M_pred, n_header, pc, r) == gt_path else "misbound"
        for c, _ in rest:
            labels.setdefault((r, c), "unaligned")
        for c in amb:
            labels[(r, c)] = "ambiguous"
    return labels, extras


def _matrix_cn(counter):
    return {f"{LABEL_CN[a]}→{LABEL_CN[b]}": n for (a, b), n in sorted(counter.items())}


def audit_binding(runs, examples_limit=4):
    """Part A over the delivered (second) final evaluation."""
    split = runs / "final"
    man = _j(split / "judge" / "manifest.json")
    meta = {r["id"]: r for r in man["rows"]}
    run_p0 = {r["id"]: r["otsl"] for r in _j(runs / "runs" / "P0-final.json")["rows"]}
    run_p2 = {r["id"]: r["otsl"] for r in _j(runs / "runs" / "P2-final.json")["rows"]}
    judged = {r["id"]: r for r in _j(runs / "judged" / "P2-final.json")["records"]}
    matrix = Counter()
    labels_p0, labels_p2 = {}, {}
    extras = {"P0": 0, "P2": 0}
    common = 0
    kinds = {}                                             # (id, r, c) → [content classes]
    w2o_ids = sorted(k for k, r in judged.items() if r["bucket"] == "wrong_to_other_wrong")
    per_table = {}
    for sid, m in meta.items():
        gt = _j(split / "judge" / f"{sid}.json")
        M_gt = J.dense_from_grid(otsl.from_otsl(otsl.to_otsl(gt["grid"]))["grid"])
        H = gt["header_rows"]
        g_paths = gt["header_paths"]
        lab0, ex0 = label_sample(_dense(run_p0[sid]), M_gt, H, g_paths)
        lab2, ex2 = label_sample(_dense(run_p2[sid]), M_gt, H, g_paths)
        extras["P0"] += ex0
        extras["P2"] += ex2
        common += len(lab0)
        labels_p0[sid] = lab0
        labels_p2[sid] = lab2
        for key, la in lab0.items():
            matrix[(la, lab2[key])] += 1
            r, c = key
            cell = M_gt[r][c] if r < len(M_gt) and c < len(M_gt[r]) else None
            t = J._norm(cell.get("text", "")) if cell else ""
            kinds[(sid, r, c)] = kind_of(t)
        if sid in w2o_ids:
            per_table[sid] = _table_binding_migration(sid, m, lab0, lab2, kinds)
    agg = {
        "common_gt_cells": common,
        "matrix": _matrix_cn(matrix),
        "matrix_sum_check": sum(matrix.values()),
        "aligned_both": sum(n for (a, b), n in matrix.items() if a in ("correct", "misbound") and b in ("correct", "misbound")),
        "new_coverage": matrix[("unaligned", "correct")] + matrix[("unaligned", "misbound")],
        "lost_coverage": matrix[("correct", "unaligned")] + matrix[("misbound", "unaligned")],
        "correct_to_wrong": matrix[("correct", "misbound")],
        "correct_to_missing": matrix[("correct", "unaligned")],
        "wrong_to_correct": matrix[("misbound", "correct")] + matrix[("unaligned", "correct")],
        "extra_pred_cells": extras,
        "by_variant": _by_group(meta, labels_p0, labels_p2, "variant"),
        "by_template": _by_group(meta, labels_p0, labels_p2, "template"),
    }
    key_cat = {}
    for cat in ("numeric", "unit", "signed", "amount"):
        cc = Counter()
        changed, worsened = [], []
        for (sid, r, c), ks in kinds.items():
            if cat not in ks:
                continue
            la, lb = labels_p0[sid][(r, c)], labels_p2[sid][(r, c)]
            cc[(la, lb)] += 1
            if la != lb and "ambiguous" not in (la, lb):
                changed.append((sid, r, c))
                if la == "correct":
                    worsened.append((sid, r, c))
        key_cat[cat] = {"matrix": _matrix_cn(cc), "changed_cells": len(changed),
                        "changed_tables": len({s for s, _, _ in changed}),
                        "changed_sources": len({s.rsplit("-", 1)[0] for s, _, _ in changed}),
                        "worsened_cells": len(worsened),
                        "worsened_tables": len({s for s, _, _ in worsened}),
                        "worsened_sources": len({s.rsplit("-", 1)[0] for s, _, _ in worsened})}
    agg["key_cells"] = key_cat
    cls_count = Counter()
    cls_examples = {}
    for sid, t in per_table.items():
        cls_count[t["class"]] += 1
        cls_examples.setdefault(t["class"], sid)
    agg["w2o_tables"] = {"n": len(per_table), "class_counts": dict(cls_count), "example_ids": cls_examples,
                         "detail": [per_table[s] for s in sorted(per_table)]}
    agg["counterexamples"] = _counterexamples(per_table, split, run_p0, run_p2, examples_limit)
    agg["conventions"] = ("身份=(来源id,变体,真值逻辑行,真值叶列,完整表头路径)；同一真值行内重复文本的格两侧均记 证据不足，"
                          "不参与配对（预测侧承载该歧义文本的格也不计为额外预测格）；其余按冻结裁判的同行单调文本匹配（LCS）"
                          "配对，预测中未被配对的格计入 额外预测格；配对格按预测列的表头路径是否等于该格自身列的真值路径判 "
                          "正确/错绑。四类标签的总和等于共同 GT 格数。")
    return agg


def _table_binding_migration(sid, meta, lab0, lab2, kinds):
    """Per-table repaired / broken counts over key (numeric-class) GT cells."""
    repaired = broken = ambiguous = 0
    for key, la in lab0.items():
        lb = lab2[key]
        if not kinds.get((sid, key[0], key[1])):
            continue
        if "ambiguous" in (la, lb):
            ambiguous += 1
        elif la != "correct" and lb == "correct":
            repaired += 1
        elif la == "correct" and lb != "correct":
            broken += 1
    if ambiguous and not (repaired or broken):
        cls = "无法判断"
    elif repaired and broken:
        cls = "有得有失"
    elif repaired:
        cls = "仅改善"
    elif broken:
        cls = "仅恶化"
    else:
        cls = "无变化"
    return {"id": sid, "template": meta["template"], "variant": meta["variant"], "faults": meta["faults"],
            "repaired": repaired, "broken": broken, "ambiguous_key_cells": ambiguous, "class": cls}


def _by_group(meta, labels_p0, labels_p2, field):
    out = {}
    for g in sorted({m[field] for m in meta.values()}):
        cc = Counter()
        for sid, m in meta.items():
            if m[field] != g:
                continue
            for key, la in labels_p0[sid].items():
                cc[(la, labels_p2[sid][key])] += 1
        out[g] = _matrix_cn(cc)
    return out


def _counterexamples(per_table, split, run_p0, run_p2, limit):
    """Minimal desensitised snippets: header + one body row of GT vs P0 vs P2 (synthetic content)."""
    prefer = [s for s, t in per_table.items() if t["class"] == "仅恶化"] + \
             [s for s, t in per_table.items() if t["class"] == "有得有失"] + \
             [s for s, t in per_table.items() if t["class"] == "仅改善"]

    def row_texts(M, r):
        if M is None or r >= len(M):
            return None
        seen, out_ = set(), []
        for cell in M[r]:
            if cell is None or id(cell) in seen:
                continue
            seen.add(id(cell))
            out_.append(cell.get("text", ""))
        return out_

    out = []
    for sid in prefer[:limit]:
        t = per_table[sid]
        gt = _j(split / "judge" / f"{sid}.json")
        M_gt = J.dense_from_grid(otsl.from_otsl(otsl.to_otsl(gt["grid"]))["grid"])
        M0, M2 = _dense(run_p0[sid]), _dense(run_p2[sid])
        out.append({"id": sid, "template": t["template"], "faults": t["faults"], "class": t["class"],
                    "note": "真值/输入/输出均为模拟器生成的合成内容",
                    "gt_header_row": row_texts(M_gt, 0), "gt_row1": row_texts(M_gt, gt["header_rows"]),
                    "p0_row1": row_texts(M0, gt["header_rows"]), "p2_row1": row_texts(M2, gt["header_rows"]),
                    "repaired": t["repaired"], "broken": t["broken"]})
    return out


# ---------------------------------------------------------------------------------------------
# B · abstention return behaviour
# ---------------------------------------------------------------------------------------------

def audit_abstain(runs):
    split = runs / "final"
    man = _j(split / "judge" / "manifest.json")
    meta = {r["id"]: r for r in man["rows"]}
    judged = {r["id"]: r for r in _j(runs / "judged" / "P2-final.json")["records"]}
    run_p2 = {r["id"]: r for r in _j(runs / "runs" / "P2-final.json")["rows"]}
    in_otsl = {p.stem: _j(p)["otsl"] for p in (split / "inputs").glob("*.json") if p.name != "manifest.json"}
    cats = Counter()
    modified, serialization_only = [], []
    text_multiset_broken = 0
    for sid, rec in judged.items():
        if not rec["abstained"]:
            continue
        inp, out = in_otsl[sid], run_p2[sid]["otsl"]
        raw_eq = inp == out
        canon_eq = J.anchors_set(_dense(inp)) == J.anchors_set(_dense(out))
        if _anchor_texts(inp) != _anchor_texts(out):
            text_multiset_broken += 1
        if raw_eq:
            cat = "无须修改"
        elif canon_eq:
            cat = "仅序列化变化"
            serialization_only.append(sid)
        else:
            cat = "已修改后停止"
            modified.append(sid)
        cats[cat] += 1
    detail = []
    for sid in sorted(modified):
        rec, row = judged[sid], run_p2[sid]
        detail.append({"id": sid, "template": meta[sid]["template"], "variant": meta[sid]["variant"],
                       "faults": meta[sid]["faults"], "abstain": rec["abstain"], "actions": rec["actions"],
                       "changed_flag": row["changed"], "bucket": rec["bucket"],
                       "input_rows": rec["input_rows"], "input_cols": rec["input_cols"],
                       "pred_rows": rec["pred_rows"], "pred_cols": rec["pred_cols"],
                       "binding_input_ok_tot": _binding_of(in_otsl[sid], split, sid),
                       "binding_output_ok_tot": _binding_of(row["otsl"], split, sid)})
    ml = [sid for sid, m in meta.items() if m["template"] == "multiline"]
    ml_abst = [s for s in ml if judged[s]["abstained"]]
    ml_other = []
    for sid in sorted(set(ml) - set(ml_abst)):
        rec, row = judged[sid], run_p2[sid]
        inp = in_otsl[sid]
        ml_other.append({"id": sid, "bucket": rec["bucket"], "changed_flag": row["changed"],
                         "raw_equal": inp == row["otsl"],
                         "canon_equal": J.anchors_set(_dense(inp)) == J.anchors_set(_dense(row["otsl"]))})
    rollback = 0
    for sid, rec in judged.items():
        if rec["abstained"] and rec["actions"] and in_otsl[sid] == run_p2[sid]["otsl"] and \
           any(a.startswith(("deleted", "re-seated", "width-permuted", "phantom")) for a in rec["actions"]):
            rollback += 1
    total = sum(cats.values())
    return {"abstained_total": total,
            "categories": {k: cats.get(k, 0) for k in ("无须修改", "仅序列化变化", "已修改后停止", "最终回退原样", "不可判断")},
            "fallback_byte_identical": {"num": cats.get("无须修改", 0), "den": total},
            "text_multiset_preserved": text_multiset_broken == 0,
            "actions_but_output_identical": rollback,
            "modified_detail": detail,
            "serialization_only_ids": serialization_only,
            "multiline": {"n": len(ml), "abstained": len(ml_abst), "others": ml_other},
            "code_note": ("repair.repair_P2 的'删除无文字空行'步骤（放弃前的早期步骤）不受门控且不回滚；此后任何放弃路径"
                          "返回的 M 都已含该删除（abstain() 返回当前 M），且 changed 标志保持 False——'changed' 的语义是"
                          "'采纳了一次修复'，不是'输出与输入不同'。裁判按输出与输入比较，故这 6 张同时计入 放弃 与 错→另一错。")}


def _binding_of(otsl_text, split, sid):
    """(ok, tot) of the frozen binding metric for one OTSL against its GT."""
    gt = _j(split / "judge" / f"{sid}.json")
    M_gt = J.dense_from_grid(otsl.from_otsl(otsl.to_otsl(gt["grid"]))["grid"])
    return list(J.binding(_dense(otsl_text), M_gt, gt["header_rows"], gt["header_paths"]))


# ---------------------------------------------------------------------------------------------
# C · the two final evaluations
# ---------------------------------------------------------------------------------------------

def audit_two_evals(runs):
    e1_runs = runs / "final-eval1"
    j1P0 = _j(e1_runs / "judged" / "P0-final.json")
    j1P2 = _j(e1_runs / "judged" / "P2-final.json")
    j2P0 = _j(runs / "judged" / "P0-final.json")
    j2P2 = _j(runs / "judged" / "P2-final.json")
    man1 = _j(e1_runs / "manifest-eval1.json")
    man2 = _j(runs / "final" / "judge" / "manifest.json")
    meta = {r["id"]: r for r in man2["rows"]}
    ids = sorted(r["id"] for r in man2["rows"])
    m1 = {r["id"]: r for r in man1["rows"]}
    rec = lambda jj: {r["id"]: r for r in jj["records"]}
    r1P0, r2P0, s1, s2 = rec(j1P0), rec(j2P0), rec(j1P2), rec(j2P2)
    h1 = dict(l.split(None, 1)[::-1] for l in (e1_runs / "image-hashes-eval1.txt").read_text(encoding="utf8").strip().splitlines())
    h2 = dict(l.split(None, 1)[::-1] for l in (runs / "final" / "image-hashes-eval2.txt").read_text(encoding="utf8").strip().splitlines())
    otsl1 = {r["id"]: r["otsl"] for r in _j(e1_runs / "runs" / "P0-final.json")["rows"]}
    in2 = {p.stem: _j(p)["otsl"] for p in (runs / "final" / "inputs").glob("*.json") if p.name != "manifest.json"}
    diff_inputs = [k for k in ids if otsl1[k] != in2[k]]
    src = lambda k: k.rsplit("-", 1)[0]
    diff_by = Counter(("clean" if not meta[k]["faults"] else "faulted", meta[k]["template"]) for k in diff_inputs)
    fp = sum(1 for k in ids if (r1P0[k]["cell_pos"][1], r1P0[k]["spans"]["gt"]) != (r2P0[k]["cell_pos"][1], r2P0[k]["spans"]["gt"]))
    man_mism = sum(1 for k in ids if m1[k]["faults"] != meta[k]["faults"] or m1[k]["template"] != meta[k]["template"] or m1[k]["variant"] != meta[k]["variant"])
    p0 = Counter()
    p0_flip = []
    for k in ids:
        a, b = r1P0[k]["input_exact"], r2P0[k]["input_exact"]
        p0[("对", "对") if a and b else (("错", "对") if (not a and b) else (("对", "错") if (a and not b) else ("错", "错")))] += 1
        if not a and b:
            p0_flip.append(k)
    flip_by = Counter(("无故障" if not meta[k]["faults"] else "注入未生效", meta[k]["template"]) for k in p0_flip)
    flip_faults = Counter(f for k in p0_flip for f in meta[k]["faults"])
    p2 = Counter()
    for k in ids:
        p2[("对" if s1[k]["structure_exact"] else "错", "对" if s2[k]["structure_exact"] else "错")] += 1
    w2r1 = {k for k in ids if s1[k]["bucket"] == "wrong_to_right"}
    w2r2 = {k for k in ids if s2[k]["bucket"] == "wrong_to_right"}
    w2o1 = {k for k in ids if s1[k]["bucket"] == "wrong_to_other_wrong"}
    w2o2 = {k for k in ids if s2[k]["bucket"] == "wrong_to_other_wrong"}
    ab1 = {k for k in ids if s1[k]["abstained"]}
    ab2 = {k for k in ids if s2[k]["abstained"]}
    ab_reasons = {"eval1": dict(Counter((r["abstain"] or "").split(":")[0] for r in s1.values() if r["abstained"])),
                  "eval2": dict(Counter((r["abstain"] or "").split(":")[0] for r in s2.values() if r["abstained"]))}
    left_w2o = [{"id": k, "faults": meta[k]["faults"], "eval2_bucket": s2[k]["bucket"], "eval2_abstain": s2[k]["abstain"]}
                for k in sorted(w2o1 - w2o2)]
    # encoding version per set, evidenced by the records themselves
    enc = {}
    for sp, jud in (("dev", "P0-dev.json"), ("challenge", "P0-challenge.json"), ("final", "P0-final.json")):
        spdir = runs / sp
        m = _j(spdir / "judge" / "manifest.json")
        jp = _j(runs / "judged" / jud)
        rr = {r["id"]: r for r in jp["records"]}
        spanned_clean = [r for r in m["rows"] if not r["faults"] and r["template"] in ("merged_header", "multi_level_header", "merged_body") and r["variant"] == "orig"]
        bad = 0
        for r in spanned_clean:
            g = _j(spdir / "judge" / f"{r['id']}.json")
            has_span = any(x.get("colspan", 1) > 1 or x.get("rowspan", 1) > 1 for row in g["grid"] for x in row)
            inp = _j(spdir / "inputs" / f"{r['id']}.json")["otsl"]
            if has_span and "<lcel>" not in inp and "<ucel>" not in inp:
                bad += 1
        clean_wrong = sum(1 for r in m["rows"] if not r["faults"] and not rr[r["id"]]["input_exact"])
        enc[sp] = {"clean_spanned_sources_with_spans_in_gt": len(spanned_clean),
                   "clean_spanned_inputs_without_span_marker": bad,
                   "clean_samples_p0_wrong": clean_wrong}
    e1_bad = 0
    for r in meta.values():
        if r["faults"] or r["template"] not in ("merged_header", "multi_level_header", "merged_body"):
            continue
        g = _j(runs / "final" / "judge" / f"{r['id']}.json")
        has_span = any(x.get("colspan", 1) > 1 or x.get("rowspan", 1) > 1 for row in g["grid"] for x in row)
        if has_span and "<lcel>" not in otsl1[r["id"]] and "<ucel>" not in otsl1[r["id"]]:
            e1_bad += 1
    enc["final_eval1_kept_runs"] = {"clean_spanned_inputs_without_span_marker": e1_bad}
    # what the algorithm side may see: per-sample input files carry ONLY the OTSL string; the
    # inputs manifest carries no template / fault / GT field (the judge manifest does)
    alg_side = {}
    for sp in ("dev", "challenge", "final"):
        spdir = runs / sp
        extra = 0
        for p in (spdir / "inputs").glob("*.json"):
            if p.name == "manifest.json":
                continue
            if set(_j(p)) != {"otsl"}:
                extra += 1
        iman = _j(spdir / "inputs" / "manifest.json")
        alg_side[sp] = {"input_files_with_extra_fields": extra,
                        "inputs_manifest_row_keys": sorted({k for r in iman["rows"] for k in r}),
                        "pixels_enter_via": "run.run_one: Image.open → pixels.analyse(img) → ctx；算法入参只有 M（OTSL）与 ctx"}
    freeze = _j(ROOT / "config" / "r005" / "prereg.json")["frozen"]["commit"]
    e1_head = _j(e1_runs / "EVALUATED.json")["head"]
    e2_measured = "5114c7db4c19a1693d882deeac804f37c8b7f3eb"
    versions = {"freeze_commit": freeze, "eval1_head": e1_head,
                "eval1_files_changed_vs_freeze": sorted(_git("diff", "--name-only", freeze, e1_head).splitlines()),
                "eval2_measured": e2_measured,
                "eval2_r005_files_changed_vs_freeze": sorted(_git("diff", "--name-only", freeze, e2_measured, "--", "scripts/r005").splitlines())}
    # timing / memory boundaries
    alg2 = [r["ms_algorithm"] for r in j2P2["records"]]
    def pct(vals, q):
        vals = sorted(vals)
        return vals[max(0, min(len(vals) - 1, int(round(q * (len(vals) - 1)))))]
    timing = {"boundary": "ms_total = 图像打开 + 像素分析 + 算法；ms_algorithm 仅算法本体；峰值 RAM 为 tracemalloc 跟踪的分配峰值，进程峰值未测",
              "p0_ms_total_p50": j2P0["overall"]["ms_p50"], "p2_ms_total_p50": j2P2["overall"]["ms_p50"],
              "p0_ms_total_p95": j2P0["overall"]["ms_p95"], "p2_ms_total_p95": j2P2["overall"]["ms_p95"],
              "p2_ms_algorithm_p50": pct(alg2, 0.5), "p2_ms_algorithm_p95": pct(alg2, 0.95),
              "p2_ms_algorithm_mean": round(sum(alg2) / len(alg2), 2),
              "peak_ram_mib_tracemalloc": {"P0": j2P0["overall"]["peak_ram_mib"], "P2": j2P2["overall"]["peak_ram_mib"]},
              "wall_s": {"P0": j2P0["overall"]["wall_s"], "P2": j2P2["overall"]["wall_s"]}}
    pg = _j(ROOT / "reports" / "r005" / "results.json")["r006"]["evidence"]["layout_per_page_ms"]
    mu = sum(pg) / len(pg)
    cv12 = math.sqrt(sum((x - mu) ** 2 for x in pg) / len(pg)) / mu
    warm = pg[1:]
    muw = sum(warm) / len(warm)
    cvw = math.sqrt(sum((x - muw) ** 2 for x in warm) / len(warm)) / muw
    rest = (sum(pg) - max(pg)) / (len(pg) - 1)
    mub = sum(pg) / len(pg)
    cvlb = math.sqrt(((max(pg) - mub) ** 2 + (len(pg) - 1) * (rest - mub) ** 2) / len(pg)) / mub
    timing["layout_cv"] = {"per_page_ms": pg, "pages": len(pg),
                           "warm11_range_pct": round(100 * (max(warm) - min(warm)) / muw, 2),
                           "warm11_cv_pct": round(100 * cvw, 2), "all12_cv_pct": round(100 * cv12, 2),
                           "all12_lower_bound_cv_pct_from_sum_and_max": round(100 * cvlb, 2),
                           "note": "样本=R004 封存 12 页的版面段事件时钟；'波动<7%' 只对 11 页暖机样本的极差/均值（6.87%）成立；"
                                   "全部 12 页的总体变异系数 8.30%，且仅由总数 19,516 ms 与最大值 2,063 ms 决定的下界已达 8.10%。"}
    return {"images_identical": sum(1 for k in h1 if h1.get(k) == h2.get(k)), "image_hashes": len(h1),
            "manifest_mismatches": man_mism, "gt_fingerprint_mismatches": fp,
            "inputs_differing": {"n": len(diff_inputs), "sources": len({src(k) for k in diff_inputs}),
                                 "by_clean_and_template": {f"{a}|{b}": n for (a, b), n in sorted(diff_by.items())},
                                 "lcel_count_changed": sum(1 for k in diff_inputs if otsl1[k].count("<lcel>") != in2[k].count("<lcel>"))},
            "p0_migration": {f"{a}→{b}": n for (a, b), n in sorted(p0.items())},
            "p0_flips": {"n": len(p0_flip), "by_group_and_template": {f"{a}|{b}": n for (a, b), n in sorted(flip_by.items())},
                         "fault_types_among_flipped": dict(flip_faults)},
            "p2_structure_migration": {f"{a}→{b}": n for (a, b), n in sorted(p2.items())},
            "repair_sets": {"eval1_w2r": len(w2r1), "eval2_w2r": len(w2r2), "intersection": len(w2r1 & w2r2),
                            "only_eval1": sorted(w2r1 - w2r2), "only_eval2": sorted(w2r2 - w2r1)},
            "other_wrong_sets": {"eval1": len(w2o1), "eval2": len(w2o2), "intersection": len(w2o1 & w2o2),
                                 "left_eval2": left_w2o},
            "abstentions": {"eval1": len(ab1), "eval2": len(ab2), "gained": len(ab2 - ab1), "lost": len(ab1 - ab2),
                            "gained_reasons": dict(Counter((s2[k]["abstain"] or "").split(":")[0] for k in ab2 - ab1)),
                            "reasons": ab_reasons},
            "encoding_version_per_set": enc, "algorithm_side_inputs": alg_side,
            "params_equal": _j(e1_runs / "runs" / "P2-final.json")["params"] == _j(runs / "runs" / "P2-final.json")["params"],
            "versions": versions, "timing_and_memory": timing,
            "labels": {"第 1 次": "原始记录（原样保留）", "第 2 次": "修复编码后的探索性复评"},
            "mechanism": {"templates_identical": True, "fault_types": 12, "policy": man2.get("policy"),
                          "isolation": {sp: _j(runs / sp / "judge" / "isolation.json") for sp in ("dev", "challenge", "final")},
                          "note": "三个集合共用同一模拟器、故障注入器、字体栈与生成策略（12/12 模板族、12/12 故障类型、同一 "
                                  "POLICY、不同种子盐）；内容摘要去重为 0 只说明没有重复内容，不证明模板族或生成机制独立，"
                                  "隔离结论限于'同一生成器的未见参数抽取'。"}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs-r005", type=Path, default=Path("runs/r005"))
    ap.add_argument("--out", type=Path, default=Path("reports/r005/audit.json"))
    ap.add_argument("--parts", default="ABC")
    ap.add_argument("--examples", type=int, default=4)
    a = ap.parse_args(argv)
    runs = a.runs_r005
    out = {}
    if "A" in a.parts:
        out["A_binding"] = audit_binding(runs, a.examples)
    if "B" in a.parts:
        out["B_abstain"] = audit_abstain(runs)
    if "C" in a.parts:
        out["C_two_evals"] = audit_two_evals(runs)
    out["meta"] = {"schema": "hd.r005.audit.v1", "parts": a.parts,
                   "inputs": {"runs_dir": str(runs),
                              "digests": {str(p.relative_to(runs)): _sha(p) for p in
                                          [runs / "judged" / "P0-final.json", runs / "judged" / "P2-final.json",
                                           runs / "runs" / "P0-final.json", runs / "runs" / "P2-final.json",
                                           runs / "final-eval1" / "judged" / "P0-final.json",
                                           runs / "final-eval1" / "judged" / "P2-final.json",
                                           runs / "final-eval1" / "manifest-eval1.json",
                                           runs / "final" / "judge" / "manifest.json",
                                           runs / "final-eval1" / "image-hashes-eval1.txt",
                                           runs / "final" / "image-hashes-eval2.txt"] if p.is_file()}},
                   "head_at_audit": _git("rev-parse", "HEAD"),
                   "note": "只读复算：未运行算法、未生成数据、未读取像素、未调用模型；示例内容均为模拟器合成的脱敏片段。"}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf8", newline="\n")
    print(json.dumps({"A_common_gt": out.get("A_binding", {}).get("common_gt_cells"),
                      "A_matrix_sum": out.get("A_binding", {}).get("matrix_sum_check"),
                      "B_modified": out.get("B_abstain", {}).get("categories", {}).get("已修改后停止"),
                      "C_p0_flips": out.get("C_two_evals", {}).get("p0_flips", {}).get("n")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
