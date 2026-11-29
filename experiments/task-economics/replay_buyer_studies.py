"""Offline reconstruction of the v1.0 exhibits with the original traces, public corpus and frozen inputs."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from retrieval_pilot import archive,build_index,documents,read_lines,retrieve


def check_file(actual,expected):
    if actual.read_bytes()!=expected.read_bytes():
        raise ValueError(f'Replay differs: {expected}')


def check_lock(path):
    record=json.loads(path.read_text())
    for name,expected in record['sha256'].items():
        if hashlib.sha256((path.parent/name).read_bytes()).hexdigest()!=expected:
            raise ValueError(f'Protocol lock does not match: {name}')


def check_searches(raw,small,large,multi):
    plan=json.loads((small/'protocol.json').read_text())
    with archive(raw,plan) as data:
        queries={q['_id']:q['text'] for q in documents(data,'queries')}
        db,freq=build_index(data)
    @lru_cache(maxsize=None)
    def search(task,tool,depth):
        return retrieve(db,freq,tool,queries[task],depth)
    one_step=loops=attempts=0
    try:
        for root in (small,large):
            for sub in ('','等长菜单复验'):
                masked={}
                for row in read_lines(root/sub/'decisions.jsonl'):
                    one_step+=1
                    letters=dict(zip('AB',row['presented']))
                    letters['N']=None
                    scores=row['option_logits']
                    if set(scores)!=set(letters) or letters[max(letters,key=scores.__getitem__)]!=row['selected']:
                        raise ValueError('Selected letter differs from stored logits')
                    if sub:
                        check=(row['prompt_token_sha256'],row['selected'])
                        if masked.setdefault(row['task_id'],check)!=check:
                            raise ValueError('Masked decisions disagree')
                    tool=row['backend'] if sub else row['selected']
                    ids=search(row['task_id'],tool,5) if tool else []
                    if ids!=row['document_ids'] or row['status']=='error':
                        raise ValueError(f"Retrieval does not reproduce for {row['run_id']}")
                    attempts+=int(bool(tool))
        for row in read_lines(multi/'decisions.jsonl'):
            loops+=1
            previous={}
            for step in row['decisions']:
                tool=step['selected']
                if tool=='stop':
                    continue
                start=previous.get(tool,0)
                ids=search(row['task_id'],tool,start+5)[start:]
                if step['status']!='completed' or ids!=step['document_ids']:
                    raise ValueError(f"Retrieval does not reproduce for {step['decision_id']}")
                attempts+=1
                previous[tool]=start+5
    finally:
        db.close()
    return dict(single_step_runs=one_step,multi_step_runs=loops,reconstructed_searches=attempts)


def replay(paper,out):
    tools=Path(__file__).resolve().parent
    billing=tools.parents[1]/'benchmark/verovobench_r'
    raw_retail=paper/'数据/τ2零售轨迹-20261128'
    small=paper/'数据/检索工具干预-20261129'
    raw=small/'原始/fiqa.zip'
    root=paper/'数据/买方度量-v1.0-20261129'
    large,multi,bills,roles=(root/n for n in ('7B同协议','多步检索','账单基线','复核名单'))
    bill_model=root/"账单模型"
    for directory in (large,multi,bills,bill_model):
        check_lock(directory/'lock.json')
    def run(script,*args):
        subprocess.run([sys.executable,'-B',str(script),*(str(a) for a in args)],check=True)
    files=0
    def match(directory,ref,names):
        nonlocal files
        for name in names:
            check_file(directory/name,ref/name)
            files+=1
    retail=out/'retail'
    run(tools/'retail_metrics.py',raw_retail/'原始',retail)
    run(tools/'decision_reversal.py',raw_retail/'原始',retail)
    match(retail,raw_retail/'全队列',['retail_runs.csv','retail_tools.csv','retail_cohorts.csv',
                                      'decision_by_task.csv','decision_summary.json'])
    run(tools/'retail_ties.py',retail/'decision_by_task.csv',roles/'tool_roles.json',retail/'summary.json')
    match(retail,roles,['summary.json'])
    audit=out/'audit'
    run(billing/'evaluate_baselines.py',bills/'protocol.json',audit)
    match(audit,bills,['predictions.csv','pairs.csv','summary.json'])
    run(billing/'credit_identifiability.py',paper/'研究设计/金标案例-20261128/GS-03',audit/'credit_bounds.json',
        '--baseline-protocol',bills/'protocol.json','--overlay',audit/'credit_amount_reference.csv')
    match(audit,bills,['credit_bounds.json','credit_amount_reference.csv'])
    run(billing/"model_bill_audit.py","score",bill_model/"protocol.json",bill_model/"decisions.jsonl",audit/"model")
    match(audit/"model",bill_model,["predictions.csv","summary.json"])
    for name,model in [('small',small),('large',large)]:
        current=out/name
        for sub in ('','等长菜单复验'):
            src,dst=model/sub,current/sub
            dst.mkdir(parents=True)
            (dst/'protocol.json').write_bytes((src/'protocol.json').read_bytes())
            run(tools/'score_retrieval.py',src/'protocol.json',raw,small/sub/'assignments.jsonl',src/'decisions.jsonl',dst)
            match(dst,src,['summary.json','outcomes.csv'])
        run(tools/'compare_proxies.py',current,current/'等长菜单复验',current/'proxy_decisions.json')
        match(current,model,['proxy_decisions.json'])
    run(tools/'model_sensitivity.py',small,large,out/'model_comparison.json')
    match(out,large,['model_comparison.json'])
    loop=out/'loop'
    loop.mkdir()
    run(tools/'multistep_retrieval.py','assign',multi/'protocol.json',raw,loop/'assignments.jsonl',
        '--prior',small/'assignments.jsonl',small/'等长菜单复验/assignments.jsonl')
    match(loop,multi,['assignments.jsonl'])
    run(tools/'score_multistep.py',multi/'protocol.json',raw,loop/'assignments.jsonl',multi/'decisions.jsonl',loop)
    match(loop,multi,['outcomes.csv','summary.json'])
    return dict(byte_identical_files=files,protocol_locks=4,**check_searches(raw,small,large,multi))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('paper_directory',type=Path)
    p.add_argument('--report',type=Path,help='Optional machine-readable result of the replay')
    args=p.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        result=replay(args.paper_directory.resolve(),Path(directory))
    result=json.dumps(result,indent=2)+'\n'
    print(result,end='')
    if args.report:
        args.report.write_text(result)
