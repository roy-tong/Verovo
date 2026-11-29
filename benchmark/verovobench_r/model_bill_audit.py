"""Run a local three-way audit on transparent event summaries or replay stored choices."""
import argparse
import csv
import hashlib
import itertools
import json
import math
from collections import Counter
from pathlib import Path

import gate2
from audit_baselines import METHODS, U


def payload(view):
    result=dict(view)
    events=result.pop('events',None)
    if events is not None:
        resolved=[e for e in events if e['outcome']=='resolved']
        groups={}
        for e in resolved:
            groups[e['operation_id']]=groups.get(e['operation_id'],False) or e['handoff']
        result['buyer_usage_summary']=dict(attempts=len(events),resolved_attempts=len(resolved),
            resolved_attempts_with_handoff=sum(e['handoff'] for e in resolved),
            resolved_operations=len(groups),resolved_operations_with_handoff=sum(groups.values()))
    return result


def cases(plan):
    start,end=plan['base_range']
    worlds,_,_=gate2.build(end)
    perms=list(itertools.permutations(plan['answers']))
    if end-start!=len(perms):
        raise ValueError('Answer orders must balance within template')
    for c in worlds:
        index=int(c['base_group_id'].rsplit('B',1)[1])
        if start<=index<end:
            for tier in gate2.LEVELS:
                full=gate2.public_input(c,tier)
                order=perms[index-start]
                options='\n'.join(f"{k}. {plan['answers'][label]}" for k,label in zip('ABC',order))
                user=json.dumps(payload(full),sort_keys=True,separators=(',',':'))+'\n\n'+options
                messages=[dict(role='system',content=plan['system']),dict(role='user',content=user)]
                digest=hashlib.sha256(json.dumps(messages,sort_keys=True).encode()).hexdigest()
                yield c,tier,full,order,messages,digest


def infer(plan, model_dir, checksums, device):
    import mlx.core as mx
    from mlx_lm import load
    for row in checksums.read_text().splitlines():
        expected,name=row.split()
        if hashlib.sha256((model_dir/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('Unexpected model file '+name)
    mx.set_default_device(mx.cpu if device=='cpu' else mx.gpu)
    model,tokenizer=load(str(model_dir))
    letters=[tokenizer.encode(k,add_special_tokens=False) for k in 'ABC']
    if any(len(k)!=1 for k in letters):raise ValueError('Non-single-token option')
    traces={}
    for _,_,_,_,messages,digest in cases(plan):
        if digest in traces:continue
        ids=tokenizer.apply_chat_template(messages,tokenize=True,add_generation_prompt=True)
        scores=model(mx.array([ids]))[0,-1,[x[0] for x in letters]].astype(mx.float32).tolist()
        traces[digest]=dict(prompt_sha256=digest,tokens=len(ids),
                            token_sha256=hashlib.sha256(json.dumps(ids,separators=(',',':')).encode()).hexdigest(),
                            logits=dict(zip('ABC',scores)))
    return traces


def score(plan, traces):
    rows=[]
    used=set()
    for c,tier,full,order,_,digest in cases(plan):
        used.add(digest)
        trace=traces[digest]
        logits=trace['logits']
        if set(logits)!=set('ABC') or not all(math.isfinite(x) for x in logits.values()):
            raise ValueError('Invalid logged logit')
        choice=max('ABC',key=logits.__getitem__)
        preds={k:f(full)['existence'] for k,f in METHODS.items()}
        preds['Qwen2.5-0.5B']=order['ABC'.index(choice)]
        for k,pred in preds.items():
            rows.append(dict(group=c['base_group_id'],case=c['instance_id'],level=tier,method=k,
                             prompt_sha256=digest,letter_order='|'.join(order),chosen_letter=choice if k=='Qwen2.5-0.5B' else '',
                             truth=c['evidence_truth'][tier]['existence'],predicted=pred))
    if used!=set(traces):
        raise ValueError('Missing or extra scored prompt')
    def counts(items):
        issued=[r for r in items if r['predicted']!=U]
        return dict(n=len(items),correct=sum(r['truth']==r['predicted'] for r in items),issued=len(issued),
                    wrong_issued=sum(r['predicted']!=r['truth'] for r in issued),
                    unsupported=sum(r['truth']==U for r in issued))
    summary={}
    for method in preds:
        sub=[r for r in rows if r['method']==method]
        summary[method]=dict(overall=counts(sub),by_tier={l:counts([r for r in sub if r['level']==l]) for l in gate2.LEVELS})
        if method=='Qwen2.5-0.5B':
            summary[method]['choice_letters']=dict(Counter(r['chosen_letter'] for r in sub))
            summary[method]['by_correct_letter']={ch:counts([r for r in sub if r['letter_order'].split('|')['ABC'.index(ch)]==r['truth']]) for ch in 'ABC'}
    return rows,summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=('run','score'))
    for name in ('protocol','traces','destination'):p.add_argument(name,type=Path)
    p.add_argument('--model-dir',type=Path)
    p.add_argument('--checksums',type=Path)
    p.add_argument('--device',choices=('cpu','gpu'),default='cpu')
    a=p.parse_args()
    plan=json.loads(a.protocol.read_text())
    if a.stage=='run':
        traces=infer(plan,a.model_dir,a.checksums,a.device)
        with a.traces.open('x') as f:
            for trace in traces.values():f.write(json.dumps(trace)+'\n')
    else:
        records=[json.loads(l) for l in a.traces.read_text().splitlines()]
        traces={t['prompt_sha256']:t for t in records}
        if len(records)!=len(traces):raise ValueError('Duplicate decision record')
    rows,summary=score(plan,traces)
    a.destination.mkdir(parents=True,exist_ok=True)
    with (a.destination/'predictions.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    (a.destination/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
