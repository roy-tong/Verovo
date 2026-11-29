"""Assign or execute an evidence-conditioned two-step retrieval policy, without grading."""
import argparse
import csv
import hashlib
import io
import itertools
import json
import random
import sqlite3
from collections import Counter
from pathlib import Path

from retrieval_pilot import archive, build_index, check_model, documents, read_lines, retrieve, write_lines


def assignments(data, plan, previous):
    hashes = [hashlib.sha256(path.read_bytes()).hexdigest() for path in previous]
    if hashes != plan['previous_assignments_sha256']:
        raise ValueError('Prior cohort checksum mismatch')
    excluded = {row['task_id'] for path in previous for row in read_lines(path)}
    with data.open('fiqa/qrels/test.tsv') as src:
        ids = {r['query-id'] for r in csv.DictReader(io.TextIOWrapper(src,encoding='utf8'),delimiter='\t')}
    rng = random.Random(plan['seed'])
    n = plan['tasks_per_block']
    questions = iter(rng.sample(sorted(ids-excluded,key=int), n * plan['blocks']))
    for block in range(1, plan['blocks']+1):
        periods = list(itertools.permutations(plan['arms'])) * (n // 6)
        positions = list(itertools.permutations(plan['arms']['ALL'])) * (n // 6)
        if len(periods) != n or len(positions) != n:
            raise ValueError('Unbalanced block')
        rng.shuffle(periods)
        rng.shuffle(positions)
        for arm_order, ordered_tools in zip(periods,positions):
            task = next(questions)
            for slot, arm in enumerate(arm_order,1):
                menu = [t for t in ordered_tools if t in plan['arms'][arm]]
                yield dict(task_id=task,block=block,arm=arm,slot=slot,presented=menu,run_id=f'fiqa-loop-{task}-{slot}')


def choose(model, tokenizer, question, menu, plan, previous=None):
    import mlx.core as mx
    options = dict(zip('ABC', menu))
    lines = [f"{letter}. {plan['descriptions'][tool]}" for letter,tool in options.items()]
    parts = [question]
    if previous is None:
        parts.append(plan['first_instruction'])
    else:
        tool, excerpts = previous
        parts.extend([plan['next_instruction'], 'Previous search: '+plan['descriptions'][tool],
                      'Previous results: '+json.dumps(excerpts,ensure_ascii=False)])
        lines.append('N. '+plan['stop_description'])
        options['N'] = 'stop'
    parts.append('\n'.join(lines))
    messages=[{'role':'system','content':plan['system_prompt']},{'role':'user','content':'\n\n'.join(parts)}]
    ids=tokenizer.apply_chat_template(messages,tokenize=True,add_generation_prompt=True)
    labels=[tokenizer.encode(k,add_special_tokens=False) for k in options]
    if not all(len(x)==1 for x in labels):
        raise ValueError('Choice letters must be single tokens')
    scores=model(mx.array([ids]))[0,-1,[x[0] for x in labels]].astype(mx.float32).tolist()
    chosen=max(range(len(scores)),key=scores.__getitem__)
    digest=hashlib.sha256(json.dumps(ids,separators=(',',':')).encode()).hexdigest()
    return dict(options=options,selected=list(options.values())[chosen],option_logits=dict(zip(options,scores)),
                prompt_sha256=digest, input_tokens=len(ids))


def combine(pages, k):
    found = []
    for column in itertools.zip_longest(*pages):
        for item in column:
            if item is not None and item not in found:
                found.append(item)
                if len(found)==k:
                    return found
    return found


def run(data, plan, records, model_dir):
    from mlx_lm import load
    model,tok=load(str(model_dir))
    queries={q['_id']:q['text'] for q in documents(data,'queries')}
    db,freq=build_index(data)
    try:
        for row in records:
            previous, decisions, pages = None, [], []
            seen=Counter()
            for index in (1,2):
                event=choose(model,tok,queries[row['task_id']],row['presented'],plan,previous)
                selected=event['selected']
                event.update(decision_id=f"{row['run_id']}-d{index}", document_ids=[], status='stopped')
                decisions.append(event)
                if selected=='stop':
                    break
                start=seen[selected]*plan['k']
                seen[selected]+=1
                try:
                    ranked=retrieve(db,freq,selected,queries[row['task_id']],start+plan['k'])
                    event.update(document_ids=ranked[start:],status='completed')
                except sqlite3.Error as error:
                    event.update(status='error',error_type=type(error).__name__)
                pages.append(event['document_ids'])
                if index==1:
                    excerpts=[db.execute('SELECT text FROM answers WHERE rowid=?',(doc,)).fetchone()[0][:plan['excerpt_characters']]
                              for doc in event['document_ids'][:plan['excerpt_count']]]
                    previous=(selected,excerpts)
            yield dict(**row,decisions=decisions,document_ids=combine(pages,plan['k']),supplier_charge=None)
    finally:
        db.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=('assign','run'))
    for name in ('protocol','archive','assignments'):p.add_argument(name,type=Path)
    p.add_argument('--prior',type=Path,nargs=2,required=True)
    p.add_argument('--model-dir',type=Path)
    p.add_argument('--model-checksums',type=Path)
    p.add_argument('--output',type=Path)
    a=p.parse_args()
    plan=json.loads(a.protocol.read_text())
    with archive(a.archive,plan) as data:
        scheduled=list(assignments(data,plan,a.prior))
        if a.stage=='assign':
            write_lines(a.assignments,scheduled)
        else:
            if read_lines(a.assignments)!=scheduled:
                raise ValueError('Assignment does not reproduce')
            check_model(a.model_dir,a.model_checksums)
            write_lines(a.output,run(data,plan,scheduled,a.model_dir))
