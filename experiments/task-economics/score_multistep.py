"""Reconstruct task outcomes and proxy choices from assigned public runs and external labels."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from multistep_retrieval import combine
from score_retrieval import load_records, paired, reference

PROXIES=('calls','runs_using','last_search')


def tally(rows, arm):
    subset=[r for r in rows if r['arm']==arm]
    totals={p:Counter() for p in PROXIES}
    for r in subset:
        uses=r['tools'].split('|')
        totals['calls'].update(uses)
        totals['runs_using'].update(set(uses))
        totals['last_search'].update(uses[-1:])
    return dict(assigned=len(subset),hits=sum(r['hit'] for r in subset),
                two_searches=sum(r['searches']==2 for r in subset),total_searches=sum(r['searches'] for r in subset),
                errors=sum(r['errors'] for r in subset),
                tools={k:dict(v) for k,v in totals.items()})


def analyze(rows, plan):
    rates={name:tally(rows,name) for name in plan['arms']}
    y=defaultdict(dict)
    for r in rows:
        y[r['task_id']][r['arm']]=r['hit']
    effect=paired(y,*plan['primary_contrast'],plan)
    low,high=effect['paired_bootstrap_95']
    direction='phrase' if low>0 else 'focused' if high<0 else None
    decisions={}
    for p in PROXIES:
        cnt=rates['ALL']['tools'][p]
        gap=cnt.get('phrase',0)-cnt.get('focused',0)
        observed='phrase' if gap>0 else 'focused' if gap<0 else None
        mismatch=(observed!=direction) if observed and direction else None
        decisions[p]=dict(proxy_choice=observed,effect_choice=direction,mismatch=mismatch,
                          exact_sensitivity=mismatch if effect['exact_mcnemar_p']<0.05 else None)
    return dict(arms=rates,paired_effect=effect,proxy_decisions=decisions)


def grade(plan, scheduled, observed, refs):
    if scheduled.keys()!=observed.keys():
        raise ValueError('Missing or extra run')
    rows=[]
    seen=set()
    for key, invitation in scheduled.items():
        row=observed[key]
        task, arm=invitation['task_id'],invitation['arm']
        if any(row[k]!=v for k,v in invitation.items()) or (task,arm) in seen or task not in refs:
            raise ValueError(f'Assignment or references disagree on {key}')
        seen.add((task,arm))
        steps=row['decisions']
        if len(steps)!=2 or sorted(row['presented'])!=sorted(plan['arms'][arm]):
            raise ValueError(f'Invalid menu or number of decisions for {key}')
        pages,uses,errors=[],[],0
        for i,s in enumerate(steps):
            options=dict(zip('ABC',invitation['presented']))
            if i:
                options['N']='stop'
            if s['options']!=options or set(s['option_logits'])!=set(options) or not all(math.isfinite(v) for v in s['option_logits'].values()):
                raise ValueError('Logged menu or logits are invalid')
            if s['selected']!=options[max(options,key=s['option_logits'].__getitem__)] or not s['prompt_sha256']:
                raise ValueError('Selected letter differs from logged scores')
            ids=s['document_ids']
            if len(set(ids))!=len(ids) or len(ids)>plan['k'] or not all(isinstance(d,str) for d in ids):
                raise ValueError('Malformed page')
            if s['selected']=='stop':
                if s['status']!='stopped' or ids:
                    raise ValueError('Invalid stop')
                continue
            if s['status'] not in ('completed','error') or (s['status']=='error' and ids):
                raise ValueError('Invalid execution status')
            if uses and uses[-1]==s['selected'] and set(pages[-1])&set(ids):
                raise ValueError('Repeated pages overlap')
            errors+=int(s['status']=='error')
            pages.append(ids)
            uses.append(s['selected'])
        ids=combine(pages,plan['k'])
        if ids!=row['document_ids']:
            raise ValueError('Submitted IDs differ from round-robin ranking')
        matches=sorted(set(ids)&refs[task],key=int)
        rows.append(dict(task_id=task,block=row['block'],run_id=key,arm=arm,tools='|'.join(uses),searches=len(uses),
                         errors=errors,hit=int(bool(matches)),matching_ids='|'.join(matches)))
    task_blocks=defaultdict(set)
    arm_sets=defaultdict(set)
    for r in rows:
        task_blocks[r['task_id']].add(r['block'])
        arm_sets[r['task_id']].add(r['arm'])
    if (len(task_blocks)!=plan['blocks']*plan['tasks_per_block'] or any(len(b)!=1 for b in task_blocks.values())
        or any(a!=set(plan['arms']) for a in arm_sets.values())
        or Counter(next(iter(b)) for b in task_blocks.values())!=Counter({b:plan['tasks_per_block'] for b in range(1,plan['blocks']+1)})):
        raise ValueError('Incomplete blocks')
    return rows


def summary(plan,rows):
    blocks={b:analyze([r for r in rows if r['block']==b],plan) for b in range(1,plan['blocks']+1)}
    h7={}
    for p in PROXIES:
        h7[p]={}
        for metric in ('mismatch','exact_sensitivity'):
            values=[b['proxy_decisions'][p][metric] for b in blocks.values()]
            known=[v for v in values if v is not None]
            h7[p][metric]=dict(eligible=len(known),unresolved=len(values)-len(known),mismatches=sum(known),
                               rate=sum(known)/len(known) if known else None)
    return dict(pooled=analyze(rows,plan),blocks=blocks,H7_by_proxy=h7,actual_supplier_charge=None,
                cost_per_buyer_accepted_task=None)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('protocol','archive','assignments','decisions','destination'):p.add_argument(name,type=Path)
    a=p.parse_args()
    plan=json.loads(a.protocol.read_text())
    rows=grade(plan,load_records(a.assignments),load_records(a.decisions),reference(a.archive,plan))
    a.destination.mkdir(exist_ok=True,parents=True)
    with (a.destination/'outcomes.csv').open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    (a.destination/'summary.json').write_text(json.dumps(summary(plan,rows),indent=2)+'\n')
