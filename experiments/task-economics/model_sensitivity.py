"""Compare two fixed routers on identical tasks and check prompt-token equality."""
import argparse
import csv
import json
import random
import statistics
from collections import Counter
from pathlib import Path

from score_retrieval import load_records, quantile


def read_hits(directory):
    with (directory/'outcomes.csv').open() as stream:
        rows=list(csv.DictReader(stream))
    return {(r['task_id'],r['arm']):int(r['graded_hit']) for r in rows}


def compare(small,large):
    sets=[load_records(d/'decisions.jsonl') for d in (small,large)]
    if sets[0].keys()!=sets[1].keys():
        raise ValueError('Runs differ')
    if any(any(a[k]!=sets[1][run][k] for k in ('task_id','slot','arm','presented')) for run,a in sets[0].items()):
        raise ValueError('Assignments differ')
    tokens_equal=sum(a['prompt_token_sha256']==sets[1][run]['prompt_token_sha256'] for run,a in sets[0].items())
    first=[]
    for data in sets:
        controls=[r for r in data.values() if r['arm']=='G0']
        first.append(dict(n=len(controls),first=sum(r['selected']==r['presented'][0] for r in controls),
                          abstain=sum(r['selected'] is None for r in controls)))
    hits=[read_hits(p) for p in (small,large)]
    if hits[0].keys()!=hits[1].keys() or len(hits[0])!=len(sets[0]):
        raise ValueError('Paired outcomes differ in membership')
    ids=sorted({task for task,arm in hits[0]},key=int)
    changes=[(hits[1][q,'G1']-hits[1][q,'G0'])-(hits[0][q,'G1']-hits[0][q,'G0']) for q in ids]
    rng=random.Random(112907)
    draws=sorted(sum(rng.choices(changes,k=len(ids)))/len(ids) for _ in range(10000))
    return dict(n_tasks=len(ids),n_runs_per_router=len(sets[0]),matching_prompt_token_hashes=tokens_equal,
                baseline_first_choice_by_model=dict(zip(('0.5B','7B'),first)),
                model_difference_in_primary_effect=statistics.mean(changes),
                exploratory_task_bootstrap_95=[quantile(draws,p) for p in (0.025,0.975)])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ('small','large','output'):parser.add_argument(field,type=Path)
    a=parser.parse_args()
    report={name:compare(a.small/sub,a.large/sub) for name,sub in [('offered',''),('masked','等长菜单复验')]}
    a.output.write_text(json.dumps(report,indent=2)+'\n')
