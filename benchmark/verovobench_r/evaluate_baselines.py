"""Evaluate public-input methods and score with sealed fixture labels on new base groups."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

import gate2
from audit_baselines import D,N,U,METHODS


def serialize(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()


def padded_control(low,full):
    control=dict(low,attachment='')
    length=len(serialize(full))-len(serialize(control))
    if length<0:
        raise ValueError('Control would be longer than treatment')
    control['attachment']='x'*length
    if len(serialize(control))!=len(serialize(full)):
        raise ValueError('Length control failed')
    return control


def collect(plan):
    end=plan['base_range'][1]
    cases,pairs,_=gate2.build(end)
    approved={f'{m}-B{i:03}' for m in gate2.MECHANISMS for i in range(plan['base_range'][0],end)}
    cases=[c for c in cases if c['base_group_id'] in approved]
    if len(cases)!=3*len(approved):
        raise ValueError('Incorrect case count')
    outputs,cache={},{}
    def predict(payload):
        digest=hashlib.sha256(serialize(payload)).hexdigest()
        if digest not in cache:
            # No ID, tier, label, mechanism, other world or scorer state goes to a method.
            cache[digest]={k:fn(json.loads(serialize(payload))) for k,fn in METHODS.items()}
        return digest,cache[digest]
    rows=[]
    for c in cases:
        for tier in gate2.LEVELS:
            visible=gate2.public_input(c,tier)
            digest,pred=predict(visible)
            if digest!=c['projection_sha256'][tier]:
                raise ValueError('Public view hash mismatch')
            truth=c['evidence_truth'][tier]
            required=isinstance(truth['diagnosis'],dict) and truth['diagnosis']['amount']=='COMPLETE'
            delta=int(Decimal(str(c['world_truth']['total_delta']))*100) if required else None
            outputs[(c['instance_id'],tier)]=pred
            for k,v in pred.items():
                rows.append(dict(group=c['base_group_id'],case=c['instance_id'],tier=tier,input_hash=digest,
                                 method=k,label=truth['existence'],prediction=v['existence'],reason=v['reason'],
                                 amount_required=required,reference_delta_cents=delta,predicted_delta_cents=v['delta_cents']))
        if c['mechanism']=='E02':
            control=padded_control(gate2.public_input(c,'E1'),gate2.public_input(c,'E2'))
            outputs[(c['instance_id'],'filler')]=predict(control)[1]
    paired=[]
    for p in pairs:
        if p['base_group_id'] not in approved or p['pair_type']!='EXISTENCE':
            continue
        low,high=p['worlds']
        for k in METHODS:
            def labels(tier):
                return [outputs[(c,tier)][k]['existence'] for c in (low,high)]
            undecided=labels('E1')==[U,U]
            paired.append(dict(group=p['base_group_id'],method=k,both_defer_E1=undecided,
                               completed_with_key=undecided and labels('E2')==[N,D],
                               completed_with_filler=undecided and labels('filler')==[N,D]))
    return rows,paired


def metrics(rows):
    issued=[r for r in rows if r['prediction']!=U]
    amounts=[r for r in rows if r['predicted_delta_cents'] is not None]
    need=[r for r in rows if r['amount_required']]
    return dict(n=len(rows),correct=sum(r['prediction']==r['label'] for r in rows),decisions=len(issued),
                wrong_decisions=sum(r['prediction']!=r['label'] for r in issued),
                unjustified_decisions=sum(r['label']==U for r in issued),
                amount_required=len(need),amount_issued=len(amounts),
                amount_exact=sum(r['amount_required'] and r['reference_delta_cents']==r['predicted_delta_cents'] for r in amounts),
                amount_overclaim=sum(not r['amount_required'] for r in amounts),
                confusion=dict(sorted(Counter(f"{r['label']} -> {r['prediction']}" for r in rows).items())))


def write_csv(out,rows):
    with out.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('protocol',type=Path)
    p.add_argument('destination',type=Path)
    a=p.parse_args()
    plan=json.loads(a.protocol.read_text())
    rows,paired=collect(plan)
    a.destination.mkdir(exist_ok=True,parents=True)
    write_csv(a.destination/'predictions.csv',rows)
    write_csv(a.destination/'pairs.csv',paired)
    reports={}
    for k in METHODS:
        scope=[r for r in rows if r['method']==k]
        detail={tier:metrics([r for r in scope if r['tier']==tier]) for tier in gate2.LEVELS}
        pair_scope=[r for r in paired if r['method']==k]
        reports[k]=dict(overall=metrics(scope),by_tier=detail,
                        retry_pairs=dict(n=len(pair_scope),with_key=sum(r['completed_with_key'] for r in pair_scope),
                                         with_filler=sum(r['completed_with_filler'] for r in pair_scope)))
    (a.destination/'summary.json').write_text(json.dumps(reports,indent=2)+'\n')
