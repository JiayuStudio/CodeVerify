"""Recompute the archived 72-case CAD scores without model calls or CAD dependencies."""
import csv
import json
import math
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
STAGES = ('base', 'control', 'aid')


def read(name):
    return json.loads((BASE/name).read_text(encoding='utf-8'))


def require(condition, where):
    if not condition:
        raise ValueError(f'Unexpected benchmark data at {where}')


def target(key, data):
    if key[0] in 'ABC':
        line, (x, y), (sx, sy), deg, expected = data
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        actual = []
        for u, v in (line[:2], line[2:]):
            actual.extend([x+sx*u*c-sy*v*s, y+sx*u*s+sy*v*c])
        return int(any(max(abs(a-b) for a, b in zip(actual, segment, strict=True)) <= 0.05
                       for segment in (expected, expected[2:]+expected[:2])))
    if key[0] in 'DE':
        p, q, bore, pin, gap = data
        return int(bore-pin-math.dist(p, q) >= gap)
    length, width, thickness, r, q, expected, tolerance = data
    volume = thickness*(length*width-math.pi*(r*r+q*q))
    return int(abs(volume-expected) <= tolerance)


def measurement(k, rec):
    if k[0] in 'ABC':
        return rec['lines'][0]
    if k[0] in 'DE':
        return [rec['min_clearance_mm'], rec['max_overlap_mm3']]
    return rec['volume_mm3']


def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def run():
    cases, measures = read('cases.json'), read('measurements.json')
    logs, summary = read('sessions.json'), read('summary.json')
    with (BASE/'decisions.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f))[1:]
    ids = {g+str(n).zfill(2) for g in 'ABCDEF' for n in range(1, 13)}
    require(len(rows) == 72 and set(cases) == set(measures) == {r[0] for r in rows} == ids, 'keys')
    votes = {s: {} for s in STAGES}
    tokens = {}
    for g in 'ABCDEF':
        batch = {k: v['data'] for k, v in cases.items() if k[0] == g}
        obs = {k: measurement(k, measures[k]) for k in batch}
        for stage in STAGES:
            msg = logs[g][stage]
            require((msg['provider'], msg['model'], msg['effort']) == ('step', 'step-5', 'high'), g)
            pairs = json.loads(msg['reply'], object_pairs_hook=list)
            require(len(pairs) == len(batch) and set(dict(pairs)) == set(batch), (g, stage))
            require(all(type(v) is int and v in (0, 1) for _, v in pairs), (g, stage))
            require(pack(batch) in msg['prompt'] and 'gold' not in msg['prompt'], (g, stage))
            if stage != 'base':
                require(logs[g]['base']['reply'].strip() in msg['prompt'] or
                        pack(json.loads(logs[g]['base']['reply'])) in msg['prompt'], (g, stage))
            if stage == 'aid':
                require(msg['prompt'].endswith(pack(obs)), g)
            votes[stage].update(pairs)
            tokens[g, stage] = sum(u['totalTokens'] for u in msg['usage'])
    for row in rows:
        k = row[0]
        case, rec = cases[k], measures[k]
        require(case['gold'] == target(k, case['data']) == int(row[2]), k)
        require(row[1] == case['filename'] and row[10] == case['sha256'], k)
        require(list(map(int, row[3:6])) == [votes[s][k] for s in STAGES], k)
        require(row[6:9] == [rec['supplemental'], rec['combined'], rec['secondary']], k)
        require(json.loads(row[9]) == measurement(k, rec), k)
    for group in ('AB', 'C', 'DE', 'F', 'ABCDEF'):
        keys = {k for k in ids if k[0] in group}
        correct = [{k for k in keys if votes[s][k] == cases[k]['gold']} for s in STAGES]
        base, control, aid = correct
        stats = dict(n=len(keys), correct=list(map(len, correct)),
                     tokens=[sum(tokens[g, s] for g in group) for s in STAGES],
                     fixed=len(aid-base), regressed=len(base-aid),
                     control_fixed=len(aid-control), control_regressed=len(control-aid),
                     delta_pp=round(100*(len(aid)-len(base))/len(keys), 2),
                     control_delta_pp=round(100*(len(aid)-len(control))/len(keys), 2))
        require(stats == summary[group], group)
        print(group, len(keys), stats['correct'], stats['tokens'], stats['delta_pp'], stats['control_delta_pp'])
    for gold, label in [(0, 'false_accept'), (1, 'false_reject')]:
        require([sum(votes[s][k] != gold for k in ids if cases[k]['gold'] == gold)
                 for s in STAGES] == summary[label], label)
    require(sorted(ids-aid) == summary['missed'], 'missed')
    require(Counter(r['supplemental'] for r in measures.values()) == summary['tool'], 'tool')
    require(sum(bool(r['secondary']) for r in measures.values()) == summary['secondary'], 'secondary')


if __name__ == '__main__':
    run()
