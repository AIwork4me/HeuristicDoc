"""Evaluator-only source-cluster bootstrap for R006 paired table metrics.
Input: aligned JSONL rows from table_judge. Seed 20261231, 10000 resamples.
"""
from __future__ import annotations
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

STATES = ('C', 'W', 'U', 'I')
PAIRS = tuple(a + b for a in STATES for b in STATES)
IDX = {p: i for i, p in enumerate(PAIRS)}


def _point(rows):
    c = Counter(r['a'] + r['b'] for r in rows)
    m = {p: c.get(p, 0) for p in PAIRS}
    n = sum(m.values())
    old = sum(m['C' + s] for s in STATES)
    new = sum(m[s + 'C'] for s in STATES)
    harm = old - m['CC']
    return {'n': n, 'old_correct': old, 'new_correct': new,
            'delta_pp': (100.0 * (new - old) / n) if n else None,
            'repair': new - m['CC'], 'harm': harm,
            'regression_rate': (harm / old) if old else None, 'matrix': m}


def _table_point(rows):
    tables = {}
    for r in rows:
        key = (r['source'], r['table'])
        meta = (r['exact_a'], r['exact_b'], r['changed'], r['abstain'], r['same_bytes'])
        if key in tables and tables[key] != meta:
            raise ValueError('conflicting table metadata')
        tables[key] = meta
    exact_a = sum(1 for m in tables.values() if m[0])
    exact_b = sum(1 for m in tables.values() if m[1])
    loss = sum(1 for m in tables.values() if m[0] and not m[1])
    gain = sum(1 for m in tables.values() if not m[0] and m[1])
    changed = sum(1 for m in tables.values() if m[2])
    return {'tables': len(tables), 'exact_a': exact_a, 'exact_b': exact_b,
            'table_gain': gain, 'table_loss': loss,
            'table_regression_rate': (loss / exact_a) if exact_a else None,
            'changed_tables': changed}


def _matrices(rows):
    by_source = defaultdict(lambda: np.zeros(16, dtype=np.int64))
    by_source_table = defaultdict(lambda: np.zeros(3, dtype=np.int64))  # exact_a, loss, gain
    seen = {}
    for r in rows:
        by_source[r['source']][IDX[r['a'] + r['b']]] += 1
        key = (r['source'], r['table'])
        meta = (r['exact_a'], r['exact_b'], r['changed'], r['abstain'], r['same_bytes'])
        if key in seen and seen[key] != meta:
            raise ValueError('conflicting table metadata')
        seen[key] = meta
    for (source, table), meta in seen.items():
        by_source_table[source][0] += int(meta[0])
        by_source_table[source][1] += int(meta[0] and not meta[1])
        by_source_table[source][2] += int(not meta[0] and meta[1])
    keys = sorted(by_source)
    return keys, np.stack([by_source[k] for k in keys]), np.stack([by_source_table[k] for k in keys])


def _percentiles(values):
    values = np.asarray(values, dtype=float)
    valid = np.isfinite(values)
    if not valid.any():
        return None, None, int((~valid).sum())
    lo, hi = np.percentile(values[valid], [2.5, 97.5])
    return float(lo), float(hi), int((~valid).sum())


def bootstrap(rows, resamples=10000, seed=20261231):
    keys, mats, tmat = _matrices(rows)
    if not keys:
        raise ValueError('no rows')
    rng = np.random.default_rng(seed)
    weights = rng.multinomial(len(keys), np.full(len(keys), 1.0 / len(keys)), size=resamples)
    counts = weights @ mats
    n = counts.sum(axis=1)
    old = counts[:, [IDX['C' + s] for s in STATES]].sum(axis=1)
    new = counts[:, [IDX[s + 'C'] for s in STATES]].sum(axis=1)
    harm = old - counts[:, IDX['CC']]
    delta = np.where(n > 0, 100.0 * (new - old) / np.where(n > 0, n, 1), np.nan)
    rr = np.where(old > 0, harm / np.where(old > 0, old, 1), np.nan)
    t = weights @ tmat
    t_labels = np.where(t[:, 0] > 0, t[:, 1] / np.where(t[:, 0] > 0, t[:, 0], 1), np.nan)
    point = _point(rows)
    table = _table_point(rows)
    dlo, dhi, dinvalid = _percentiles(delta)
    rlo, rhi, rinvalid = _percentiles(rr)
    tlo, thi, tinvalid = _percentiles(t_labels)
    old_c_sources = sum(1 for k in keys if mats[keys.index(k), :4].sum() + mats[keys.index(k), IDX['CW']:IDX['CI'] + 1].sum() > 0)
    # sources with any original C cell
    c_sources = int(sum(1 for row in mats if row[[IDX['C' + s] for s in STATES]].sum() > 0))
    upper = (1.0 - 0.05 ** (1.0 / c_sources)) if c_sources else None
    exact_sources = int(sum(1 for row in tmat if row[0] > 0))
    table_upper = (1.0 - 0.05 ** (1.0 / exact_sources)) if exact_sources else None
    critical_rows = [r for r in rows if r.get('critical')]
    return {'point': point, 'table': table,
            'independent_sources': len(keys), 'resamples': resamples, 'seed': seed,
            'bootstrap': {'delta_pp_ci95': [dlo, dhi], 'delta_pp_invalid_samples': dinvalid,
                          'regression_rate_ci95': [rlo, rhi], 'regression_rate_invalid_samples': rinvalid,
                          'table_regression_rate_ci95': [tlo, thi],
                          'table_regression_rate_invalid_samples': tinvalid},
            'source_upper_bound_95': upper, 'table_source_upper_bound_95': table_upper,
            'sources_with_original_correct_cells': c_sources,
            'sources_with_original_exact_tables': exact_sources,
            'critical': _point(critical_rows) if critical_rows else None}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('file', type=Path)
    ap.add_argument('--resamples', type=int, default=10000)
    ap.add_argument('--seed', type=int, default=20261231)
    a = ap.parse_args()
    rows = [json.loads(line) for line in a.file.read_text(encoding='utf8').splitlines() if line.strip()]
    print(json.dumps(bootstrap(rows, a.resamples, a.seed), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
