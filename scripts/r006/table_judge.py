"""R006 evaluator-only table judge for official OmniDocBench GT and sealed predictions.

Pure offline/scoring: no model, network or prediction routing. Reads official GT HTML tables and
sealed Markdown/evidence, matches GT tables to frozen P0R detection blocks by polygon IoU, parses
rowspan/colspan/thead/th structure, emits GT-cell paired states C/W/U/I and ZG summaries.
Never import from a predictor. See task/R006/DATA.md and METRICS.md.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from lxml import html as LH
from scipy.optimize import linear_sum_assignment

GT_SHA = 'a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496'
IOU_MIN = 0.5
COMPONENTS = ('text_block', 'display_formula', 'table', 'reading_order')


def sha_bytes(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return sha_bytes(Path(path).read_bytes())


def norm_text(text):
    s = unicodedata.normalize('NFC', str(text or ''))
    s = s.replace('\xa0', ' ')
    return re.sub(r'\s+', ' ', s).strip()


def _tag(node):
    return node.tag.split('}')[-1].lower() if isinstance(node.tag, str) else ''


def parse_table_html(html_text):
    """Parse the first table into anchor cells with spans and header evidence."""
    if not isinstance(html_text, str) or '<table' not in html_text.lower():
        return None
    try:
        root = LH.fromstring(html_text)
    except Exception:
        return None
    tables = [root] if _tag(root) == 'table' else root.xpath('//table')
    if not tables:
        return None
    table = tables[0]
    trs = []
    for tr in table.xpath('.//tr'):
        parents = [a for a in tr.iterancestors() if _tag(a) == 'table']
        if parents and parents[0] is not table:
            continue
        trs.append(tr)
    if not trs:
        return None
    occupied, cells = set(), []
    for r, tr in enumerate(trs):
        in_thead = any(_tag(a) == 'thead' for a in tr.iterancestors())
        col = 0
        for cell in tr:
            tag = _tag(cell)
            if tag not in ('td', 'th'):
                continue
            while (r, col) in occupied:
                col += 1
            try:
                rowspan = max(1, int(cell.get('rowspan', '1') or '1'))
            except ValueError:
                rowspan = 1
            try:
                colspan = max(1, int(cell.get('colspan', '1') or '1'))
            except ValueError:
                colspan = 1
            text = norm_text(cell.text_content())
            header_flag = (tag == 'th' or in_thead or bool(cell.get('scope'))
                           or bool(cell.get('headers')))
            cells.append({'row': r, 'col': col, 'rowspan': rowspan, 'colspan': colspan,
                          'text': text, 'tag': tag, 'header_flag': bool(header_flag),
                          'scope': cell.get('scope'), 'headers_attr': cell.get('headers')})
            for dr in range(rowspan):
                for dc in range(colspan):
                    occupied.add((r + dr, col + dc))
            col += colspan
    if not cells:
        return None
    n_rows = max(len(trs), max(c['row'] + c['rowspan'] for c in cells))
    n_cols = max(c['col'] + c['colspan'] for c in cells)
    header_evidence = any(c['header_flag'] for c in cells)
    grid = {'n_rows': n_rows, 'n_cols': n_cols, 'cells': cells,
            'anchors': {(c['row'], c['col']): c for c in cells},
            'header_evidence': header_evidence}
    return grid


def _header_path(grid, cell):
    if not grid['header_evidence']:
        return None
    if cell['header_flag']:
        return ()
    paths = []
    for col in range(cell['col'], cell['col'] + cell['colspan']):
        rows = []
        for h in grid['cells']:
            if (h['header_flag'] and h['row'] < cell['row']
                    and h['col'] <= col < h['col'] + h['colspan']):
                rows.append((h['row'], h['col'], h['rowspan'], h['colspan'], h['text']))
        if not rows:
            return None
        paths.append(tuple(sorted(set(rows))))
    return tuple(paths)


def _base_state(g, p):
    if p is None:
        return 'U'
    if (p['rowspan'] == g['rowspan'] and p['colspan'] == g['colspan']
            and p['text'] == g['text']):
        return 'C'
    return 'W'


def compare_grid(gt_grid, pred_grid):
    """Return per-GT-cell states, binding states, table exactness and extra count."""
    states, binding = {}, {}
    evaluable_binding = 0
    for key, g in gt_grid['anchors'].items():
        p = pred_grid['anchors'].get(key) if pred_grid is not None else None
        st = _base_state(g, p)
        states[key] = st
        if pred_grid is None or not pred_grid['header_evidence'] or not gt_grid['header_evidence']:
            bst = 'I'
        elif st == 'U':
            bst = 'U'
        elif g['header_flag']:
            bst = st if st in ('C', 'W') else 'I'
        else:
            gp = _header_path(gt_grid, g)
            pp = _header_path(pred_grid, p)
            if gp is None or pp is None:
                bst = 'I'
            elif st == 'C' and gp == pp:
                bst = 'C'
            else:
                bst = 'W'
        binding[key] = bst
        if bst != 'I':
            evaluable_binding += 1
    extra = 0 if pred_grid is None else len(set(pred_grid['anchors']) - set(gt_grid['anchors']))
    exact = (pred_grid is not None and not extra and set(pred_grid['anchors']) == set(gt_grid['anchors'])
             and all(states[k] == 'C' for k in states))
    return {'states': states, 'binding': binding, 'evaluable_binding': evaluable_binding,
            'exact': exact, 'extra_anchors': extra}


def critical_text(text):
    return bool(re.search(r'[0-9]', text or '') or any(s in (text or '') for s in '$¥€£%'))


def _area(poly):
    return 0.5 * sum(poly[i][0] * poly[(i + 1) % len(poly)][1]
                     - poly[(i + 1) % len(poly)][0] * poly[i][1] for i in range(len(poly)))


def _ensure_ccw(poly):
    poly = [(float(x), float(y)) for x, y in poly]
    return list(reversed(poly)) if _area(poly) < 0 else poly


def _clip_polygon(subject, clip):
    output = list(subject)
    for i in range(len(clip)):
        if not output:
            break
        a, b = clip[i], clip[(i + 1) % len(clip)]
        input_list = output
        output = []
        def inside(p):
            return ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) >= -1e-9
        def intersect(p, q):
            x1, y1, x2, y2 = p[0], p[1], q[0], q[1]
            x3, y3, x4, y4 = a[0], a[1], b[0], b[1]
            den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
            if abs(den) < 1e-12:
                return q
            t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
            return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))
        for j in range(len(input_list)):
            p, q = input_list[j], input_list[(j + 1) % len(input_list)]
            if inside(q):
                if not inside(p):
                    output.append(intersect(p, q))
                output.append(q)
            elif inside(p):
                output.append(intersect(p, q))
    return output


def points_from_geometry(obj):
    if obj is None:
        return None
    if isinstance(obj, dict):
        for key in ('quad', 'polygon_points', 'poly', 'bbox'):
            if obj.get(key) is not None:
                pts = points_from_geometry(obj[key])
                if pts:
                    return pts
        return None
    if not isinstance(obj, (list, tuple)) or not obj:
        return None
    if len(obj) == 4 and all(isinstance(v, (int, float)) for v in obj):
        x1, y1, x2, y2 = [float(v) for v in obj]
        return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    if len(obj) == 8 and all(isinstance(v, (int, float)) for v in obj):
        return [(float(obj[i]), float(obj[i + 1])) for i in range(0, 8, 2)]
    if all(isinstance(v, (list, tuple)) and len(v) >= 2 for v in obj):
        pts = [(float(v[0]), float(v[1])) for v in obj]
        return pts if len(pts) >= 3 else None
    return None


def poly_iou(a, b):
    if a is None or b is None:
        return 0.0
    a = _ensure_ccw(a)
    b = _ensure_ccw(b)
    area_a, area_b = abs(_area(a)), abs(_area(b))
    if area_a <= 0 or area_b <= 0:
        return 0.0
    inter_poly = _clip_polygon(a, b)
    inter = abs(_area(inter_poly)) if len(inter_poly) >= 3 else 0.0
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def match_tables(gt_polys, pred_polys, threshold=IOU_MIN):
    """Exact max-cardinality then max-total-IoU bipartite matching."""
    n, m = len(gt_polys), len(pred_polys)
    if n == 0 or m == 0:
        return [], set(range(n)), set(range(m))
    size = n + m
    BIG = 1e6
    score = [[0.0] * size for _ in range(size)]
    ious = {}
    for i in range(n):
        for j in range(m):
            v = poly_iou(gt_polys[i], pred_polys[j])
            ious[(i, j)] = v
            score[i][j] = (1.0 + v) if v >= threshold else -BIG
        score[i][m + i] = 0.0
    for j in range(m):
        score[n + j][j] = 0.0
    # Square score already size x size; dummy-dummy entries remain 0.
    import numpy as np
    res = linear_sum_assignment(-np.asarray(score, dtype=float))
    matches = []
    used_g, used_p = set(), set()
    for i, j in zip(res[0], res[1]):
        if i < n and j < m and ious[(i, j)] >= threshold:
            matches.append((int(i), int(j), ious[(i, j)]))
            used_g.add(int(i))
            used_p.add(int(j))
    matches.sort()
    return matches, set(range(n)) - used_g, set(range(m)) - used_p


def load_event_index(evidence):
    index = defaultdict(list)
    path = Path(evidence) / 'events.jsonl'
    with path.open('rb') as stream:
        for line in stream:
            if line.strip():
                event = json.loads(line)
                index[event.get('page_id')].append(event)
    return index


def primary_events(evidence, uid, index):
    repaired = Path(evidence) / uid / 'repaired-events.jsonl'
    if repaired.is_file() and not repaired.is_symlink():
        return [json.loads(line) for line in repaired.read_bytes().splitlines() if line.strip()]
    return [event for event in index.get(uid, []) if event.get('trial') == 1]


def parsed_blocks(evidence, uid, events):
    objects = Path(evidence) / 'objects'
    for event in events:
        for ref in event.get('objects', []):
            if ref.get('format') != 'json':
                continue
            try:
                obj = json.loads((objects / ref['sha256']).read_bytes())
            except Exception:
                continue
            if isinstance(obj, dict) and 'parsing_res_list' in obj:
                blocks = obj['parsing_res_list']
                return blocks[0] if blocks and isinstance(blocks[0], list) else blocks
    return None


def extract_html_tables(markdown_text):
    return re.findall(r'<table\b[\s\S]*?</table>', markdown_text, flags=re.I)


def _gt_table_entries(gt_row):
    out = []
    for d in gt_row.get('layout_dets', []):
        if d.get('category_type') != 'table' or d.get('ignore', False):
            continue
        poly = d.get('poly')
        pts = points_from_geometry(poly)
        html = d.get('html')
        grid = parse_table_html(html) if isinstance(html, str) else None
        out.append({'points': pts, 'grid': grid, 'html': html})
    return out


def judge(evidence, gt_path, plan_path, manifest_path, p0r_dir, arms_root, arms, splits, out):
    evidence, gt_path, plan_path, manifest_path = map(Path, (evidence, gt_path, plan_path, manifest_path))
    p0r_dir, arms_root, out = Path(p0r_dir), Path(arms_root), Path(out)
    if sha_file(gt_path) != GT_SHA:
        raise ValueError('official GT digest mismatch')
    plan = json.loads(plan_path.read_text(encoding='utf8'))
    manifest = json.loads(manifest_path.read_text(encoding='utf8'))
    manifest_by_uid = {row['uid']: row for row in manifest}
    if len(manifest_by_uid) != 1651 or plan.get('phase') != 'full' or len(plan.get('pages', {})) != 1651:
        raise ValueError('full plan/manifest required')
    splits = set(splits)
    arms = [arm.strip() for arm in arms if arm.strip()]
    if not arms:
        raise ValueError('at least one arm required')
    if out.exists():
        raise ValueError('fresh output directory required')
    targets = sorted(Path(plan['pages'][uid]['name']).stem + '.md' for uid in plan['order'])
    for d in [p0r_dir] + [arms_root / arm.replace('+', '_') for arm in arms]:
        names = {p.name for p in d.iterdir() if p.is_file()}
        if names != set(targets):
            raise ValueError('prediction file set mismatch: ' + str(d.name))
    rows_gt = json.loads(gt_path.read_text(encoding='utf8'))
    gt_by_name = {Path(r['page_info']['image_path'].replace('\\', '/')).name: r for r in rows_gt}
    index = load_event_index(evidence)
    out.mkdir(parents=True)
    aligned = {arm: defaultdict(list) for arm in arms}
    summary = {'schema': 'hd.r006.table-judge.v1', 'gt_sha256': GT_SHA,
               'plan_sha256': sha_file(plan_path), 'manifest_sha256': sha_file(manifest_path),
               'arms': arms, 'splits': sorted(splits), 'slices': {}}
    stats = defaultdict(Counter)
    for uid in plan['order']:
        ref = manifest_by_uid[uid]
        split = ref.get('split')
        if split not in splits:
            continue
        trace = json.loads((evidence / uid / 'trace.json').read_text(encoding='utf8'))
        events = primary_events(evidence, uid, index)
        blocks = parsed_blocks(evidence, uid, events)
        if blocks is None:
            raise ValueError('parsed blocks missing')
        table_blocks = [b for b in blocks if b.get('label') == 'table']
        gt_name = Path(trace['name']).name
        gt_row = gt_by_name.get(gt_name)
        if gt_row is None:
            raise ValueError('GT page missing')
        gt_tables = _gt_table_entries(gt_row)
        stem = Path(trace['name']).stem
        md_tables = {}
        md_tables['P0R'] = extract_html_tables((p0r_dir / (stem + '.md')).read_text(encoding='utf8', errors='replace'))
        for arm in arms:
            slug = arm.replace('+', '_')
            md_tables[arm] = extract_html_tables((arms_root / slug / (stem + '.md')).read_text(encoding='utf8', errors='replace'))
        mapping_bad = (len(md_tables['P0R']) != len(table_blocks))
        arm_bad = {arm: len(md_tables[arm]) != len(table_blocks) for arm in arms}
        if mapping_bad:
            stats[split]['mapping_error_pages'] += 1
        gt_polys = [t['points'] for t in gt_tables]
        pred_polys = [points_from_geometry(b.get('quad') or b.get('polygon_points') or b.get('bbox'))
                      for b in table_blocks]
        matches, unmatched_g, unmatched_p = match_tables(gt_polys, pred_polys)
        match_by_gt = {i: j for i, j, _ in matches}
        stats[split]['gt_tables'] += len(gt_tables)
        stats[split]['gt_tables_valid_grid'] += sum(1 for t in gt_tables if t['grid'] is not None)
        stats[split]['gt_tables_invalid_grid'] += sum(1 for t in gt_tables if t['grid'] is None)
        stats[split]['gt_tables_matched'] += len(matches)
        stats[split]['gt_tables_unmatched'] += len(unmatched_g)
        stats[split]['pred_tables'] += len(table_blocks)
        stats[split]['pred_tables_extra'] += len(unmatched_p)
        for gi, gt_table in enumerate(gt_tables):
            pred_idx = match_by_gt.get(gi)
            gt_grid = gt_table['grid']
            if gt_grid is None:
                continue
            p0r_grid = None
            p0r_exact = False
            if pred_idx is not None and not mapping_bad and pred_idx < len(md_tables['P0R']):
                p0r_grid = parse_table_html(md_tables['P0R'][pred_idx])
            p0r_cmp = compare_grid(gt_grid, p0r_grid) if p0r_grid is not None else {
                'states': {k: 'U' for k in gt_grid['anchors']}, 'binding': {k: 'I' for k in gt_grid['anchors']},
                'evaluable_binding': 0, 'exact': False, 'extra_anchors': 0}
            for arm in arms:
                arm_grid = None
                if pred_idx is not None and not arm_bad[arm] and pred_idx < len(md_tables[arm]):
                    arm_grid = parse_table_html(md_tables[arm][pred_idx])
                arm_cmp = compare_grid(gt_grid, arm_grid) if arm_grid is not None else {
                    'states': {k: 'U' for k in gt_grid['anchors']},
                    'binding': {k: 'I' for k in gt_grid['anchors']},
                    'evaluable_binding': 0, 'exact': False, 'extra_anchors': 0}
                p0r_html = md_tables['P0R'][pred_idx] if pred_idx is not None and not mapping_bad and pred_idx < len(md_tables['P0R']) else None
                arm_html = md_tables[arm][pred_idx] if pred_idx is not None and not arm_bad[arm] and pred_idx < len(md_tables[arm]) else None
                same_bytes = (p0r_html == arm_html)
                changed = not same_bytes
                abstain = same_bytes
                table_id = f'{uid}:t{gi}'
                exact_a, exact_b = p0r_cmp['exact'], arm_cmp['exact']
                for key, gcell in sorted(gt_grid['anchors'].items()):
                    cell_id = f'r{key[0]}c{key[1]}'
                    aligned[arm][split].append({
                        'domain': 'OmniDocBench-v1.6_full', 'split': split, 'left': 'P0R', 'right': arm,
                        'source': ref['group'], 'table': table_id, 'cell': cell_id,
                        'a': p0r_cmp['states'][key], 'b': arm_cmp['states'][key],
                        'critical': critical_text(gcell['text']),
                        'exact_a': exact_a, 'exact_b': exact_b, 'changed': changed,
                        'abstain': abstain, 'same_bytes': same_bytes})
                    stats[split][f'arm_{arm}_position_ok'] += int(arm_cmp['states'][key] == 'C')
                    stats[split][f'arm_{arm}_binding_ok'] += int(arm_cmp['binding'][key] == 'C')
                    stats[split][f'arm_{arm}_binding_evaluable'] += int(arm_cmp['binding'][key] != 'I')
                    stats[split][f'arm_{arm}_critical'] += int(critical_text(gcell['text']))
                    stats[split][f'arm_{arm}_critical_ok'] += int(critical_text(gcell['text']) and arm_cmp['states'][key] == 'C')
                    stats[split][f'arm_{arm}_changed_tables_cells'] += int(changed)
                stats[split][f'arm_{arm}_cells'] += len(gt_grid['anchors'])
                stats[split][f'arm_{arm}_exact_tables'] += int(arm_cmp['exact'])
                stats[split][f'arm_{arm}_extra_anchors'] += arm_cmp['extra_anchors']
            stats[split]['p0r_cells'] += len(gt_grid['anchors'])
            stats[split]['p0r_position_ok'] += sum(1 for v in p0r_cmp['states'].values() if v == 'C')
            stats[split]['p0r_binding_ok'] += sum(1 for v in p0r_cmp['binding'].values() if v == 'C')
            stats[split]['p0r_binding_evaluable'] += p0r_cmp['evaluable_binding']
            stats[split]['p0r_exact_tables'] += int(p0r_cmp['exact'])
            stats[split]['p0r_extra_anchors'] += p0r_cmp['extra_anchors']
    summary['slices'] = {}
    for split in sorted(splits):
        cell = {k: int(v) for k, v in sorted(stats[split].items())}
        n_cells = cell.get('p0r_cells', 0)
        n_tables = cell.get('gt_tables', 0)
        arm_metrics = {}
        for arm in arms:
            ac = cell.get(f'arm_{arm}_cells', 0)
            aevaluable = cell.get(f'arm_{arm}_binding_evaluable', 0)
            arm_metrics[arm] = {
                'cells': ac,
                'zg_position': (cell.get(f'arm_{arm}_position_ok', 0) / ac) if ac else None,
                'zg_table': (cell.get(f'arm_{arm}_exact_tables', 0) / n_tables) if n_tables else None,
                'zg_bind': ((cell.get(f'arm_{arm}_binding_ok', 0) / ac)
                            if ac and aevaluable > 0 else None),
                'semantic_evaluable_cells': aevaluable,
                'exact_tables': cell.get(f'arm_{arm}_exact_tables', 0),
                'extra_anchors': cell.get(f'arm_{arm}_extra_anchors', 0),
                'critical_total': cell.get(f'arm_{arm}_critical', 0),
                'critical_ok': cell.get(f'arm_{arm}_critical_ok', 0),
                'changed_cell_instances': cell.get(f'arm_{arm}_changed_tables_cells', 0)}
        summary['slices'][split] = {'counts': cell, 'arms': arm_metrics,
            'p0r': {'cells': n_cells, 'position_ok': cell.get('p0r_position_ok', 0),
                    'exact_tables': cell.get('p0r_exact_tables', 0),
                    'binding_evaluable': cell.get('p0r_binding_evaluable', 0)}}
        for arm in arms:
            rows = aligned[arm][split]
            with (out / f'aligned-{arm.replace("+", "_")}-{split}.jsonl').open('x', encoding='utf8') as stream:
                for row in rows:
                    stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')
            if rows:
                sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'task' / 'R006' / 'support'))
                import paired_metrics
                summary['slices'][split]['arms'][arm]['paired'] = paired_metrics.paired(rows)
    (out / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf8')
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--evidence', type=Path, required=True)
    ap.add_argument('--gt', type=Path, required=True)
    ap.add_argument('--plan', type=Path, required=True)
    ap.add_argument('--manifest', type=Path, required=True)
    ap.add_argument('--p0r', type=Path, required=True)
    ap.add_argument('--arms-root', type=Path, required=True)
    ap.add_argument('--arms', default='P0,P2,A,B,F,V,F+recheck,V0,D')
    ap.add_argument('--splits', default='Z')
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    try:
        summary = judge(args.evidence, args.gt, args.plan, args.manifest, args.p0r, args.arms_root,
                        [a.strip() for a in args.arms.split(',') if a.strip()],
                        [s.strip() for s in args.splits.split(',') if s.strip()], args.out)
    except Exception as exc:
        print('Table judge failed:', type(exc).__name__, str(exc)[:300], file=sys.stderr)
        return 1
    print(json.dumps({s: {a: {'zg_position': m['zg_position'], 'zg_table': m['zg_table'],
                              'zg_bind': m['zg_bind'], 'cells': m['cells'], 'exact_tables': m['exact_tables']}
                          for a, m in summary['slices'][s]['arms'].items()}
                     for s in summary['slices']}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
