"""Exact attainable tie bounds for one shared tool order, and roles of disjoint leaders."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def shared_order_bounds(pairs):
    names = sorted(set().union(*(a | b for a, b in pairs)))
    size = 1 << len(names)
    touched, exclusive = [], []
    for name in names:
        touched.append(sum(1 << i for i, (a, b) in enumerate(pairs) if name in a | b))
        exclusive.append(sum(1 << i for i, (a, b) in enumerate(pairs) if name in a ^ b))
    unresolved = [(1 << len(pairs)) - 1] * size
    lower, upper = [len(pairs) + 1] * size, [-1] * size
    lower[0] = upper[0] = 0
    low_last, high_last = [None] * size, [None] * size
    for prefix in range(size):
        if prefix:
            bit = prefix & -prefix
            unresolved[prefix] = unresolved[prefix ^ bit] & ~touched[bit.bit_length()-1]
        for j in range(len(names)):
            bit = 1 << j
            if prefix & bit:
                continue
            # The first tool from either lead set resolves this task forever.
            gain = (unresolved[prefix] & exclusive[j]).bit_count()
            new = prefix | bit
            if lower[prefix] + gain < lower[new]:
                lower[new], low_last[new] = lower[prefix] + gain, j
            if upper[prefix] + gain > upper[new]:
                upper[new], high_last[new] = upper[prefix] + gain, j

    def witness(value, last):
        mask, order = size-1, []
        while mask:
            j = last[mask]
            order.append(names[j])
            mask ^= 1 << j
        order.reverse()
        decisions = sum(min(a, key=order.index) != min(b, key=order.index) for a, b in pairs)
        if decisions != value:
            raise ValueError("Priority order does not attain its stated bound")
        return dict(changed=value, priority_order=order)
    return dict(n=len(pairs), minimum=witness(lower[-1], low_last), maximum=witness(upper[-1], high_last))


def analyze(input_path, roles_path, output):
    roles = json.loads(roles_path.read_text())['decorators']
    with input_path.open() as stream:
        rows = [r for r in csv.DictReader(stream) if r['metric_left']=='runs_with_tool'
                and r['metric_right']=='runs_in_last_batch']
    cohorts, details = {}, []
    for cohort in sorted({r['cohort'] for r in rows}):
        group = [r for r in rows if r['cohort']==cohort]
        pairs = [(set(r['top_left'].split('|')), set(r['top_right'].split('|'))) for r in group]
        if len({r['task_id'] for r in group}) != len(pairs) or any('' in a|b for a,b in pairs):
            raise ValueError('Duplicate task or empty set')
        cohorts[cohort] = shared_order_bounds(pairs)
        if cohort != 'pooled':
            continue
        for row,(left,right) in zip(group,pairs):
            if left.isdisjoint(right):
                details.append(dict(task_id=row['task_id'], participation=sorted(left), last=sorted(right),
                                    participation_types=sorted({roles[n] for n in left}),
                                    last_types=sorted({roles[n] for n in right})))
    result=dict(cohorts=cohorts, disjoint=details,
                participation_types=dict(Counter('+'.join(r['participation_types']) for r in details)),
                last_types=dict(Counter('+'.join(r['last_types']) for r in details)))
    output.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('input','roles','output'):p.add_argument(key,type=Path)
    args=p.parse_args()
    analyze(args.input, args.roles, args.output)
