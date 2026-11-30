"""Frozen-source local buyer pilot. Supply a fresh output directory, inputs and MLX weights."""
import argparse
import csv
import hashlib
import json
import random
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import mlx.core as mx
from mlx_lm import load, stream_generate

FIELDS = ["Supplier", "Product", "Billing Unit", "Retry Policy", "Operation Identity",
          "Exceptions", "Evidence", "Effective Date", "Conclusion"]
TERMS = "retry reopened reopen pricing billing billable resolution resolved charge charged minute session outcome".split()


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def retrieve(pages, route):
    blocks = [(i, j, page["final_url"], text) for i, page in enumerate(pages)
              for j, text in enumerate(page["passages"])]
    if route == "A":
        blocks.sort(key=lambda row: (row[1], row[0]))
    else:
        blocks.sort(key=lambda row: -len(set(re.findall(r"[a-z]+", row[3].lower())).intersection(TERMS)))
    return [{"url": url, "text": text} for _, _, url, text in blocks[:4]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("inputs", "model", "out"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    out = args.out
    out.mkdir(exist_ok=False)
    protocol = json.loads((args.inputs / "protocol.json").read_text())
    tasks = list(csv.DictReader((args.inputs / "tasks.csv").open()))
    pages = json.loads((args.inputs / "source-snapshot.json").read_text())
    dump(out / "inputs-lock.json", {str(p.name): digest(p) for p in
         [*(args.inputs / name for name in ("tasks.csv","source-snapshot.json","protocol.json")),
          Path(__file__), args.model / "model.safetensors", args.model / "tokenizer.json",
          args.model / "config.json", args.model / "tokenizer_config.json"]})
    model, tok = load(str(args.model))
    rng = random.Random(protocol["seed"])
    usage = Counter()
    rows, blind, evidence = [], {}, {}
    def prompt_ids(text):
        return tok.apply_chat_template([{"role":"user","content":text}], tokenize=True,
                                       add_generation_prompt=True)
    for index, t in enumerate(tasks):
        id_ = t["candidate_id"]
        question = t["buyer_research_question"]
        subset = [p for p in pages if p["task"] == id_]
        menu = rng.sample(["A","B"], k=2)
        routes = menu
        route_tokens = route_output = 0
        routing = None
        if index < 4:
            prompt = question + "\nChoose one tool. " + " ".join(
                f"{letter}. {protocol[route]}" for letter, route in zip("AB", menu)) + " C. Abstain. Reply with one letter."
            ids = prompt_ids(prompt)
            logits = model(mx.array([ids]))[0,-1]
            scores = [float(logits[tok.encode(l, add_special_tokens=False)[-1]].item()) for l in "ABC"]
            k = max(range(3), key=lambda i:scores[i])
            routes = [menu[k] if k < 2 else "abstain"]
            route_tokens,route_output = len(ids),1
            routing = dict(prompt=prompt,scores=scores,chosen="ABC"[k])
            if k<2: usage[menu[k]]+=1
        if index == 4:
            rec = max("AB",key=lambda r:usage[r]) if usage["A"]!=usage["B"] else None
            dump(out / "discovery-lock.json", {"participation":dict(usage),"recommendation":rec,
                 "discovery_sha256":digest(out / "discovery.json")})
        for route in routes:
            start = time.monotonic()
            at = datetime.now(timezone.utc).isoformat()
            blocks = retrieve(subset,route) if route!="abstain" else []
            doc = "\n".join(f"[{i+1}] {b['text']}" for i,b in enumerate(blocks))
            prompt = (question + "\nUse only the passages. Write one line for each of these fields: "
                + ", ".join(FIELDS) + ". For Evidence copy one exact quote. Write unknown for any unsupported term.\n"
                + doc)
            ids = prompt_ids(prompt)
            response = ""
            for part in stream_generate(model,tok,prompt=ids,max_tokens=protocol["maximum_generated_tokens"]):
                response += part.text
            key = f"{rng.getrandbits(64):016x}"
            rows.append(dict(id=key,task=id_,route=route,menu=menu,started_utc=at,
                answer_and_retrieval_seconds=time.monotonic()-start,routing=routing,operation_id=f"op-{key}",
                request_id=f"local-{key}",tool_calls=int(route!="abstain"),retries=0,passages=blocks,
                prompt=prompt,response=response,routing_input_tokens=route_tokens,routing_decisions=route_output,
                prompt_tokens=len(ids),generation_tokens=part.generation_tokens,finish_reason=part.finish_reason,
                scenario_credits={"A":1,"B":2,"abstain":0}[route],cash=None,human_acceptance=None))
            blind[key]={"task":id_,"question":question,"answer":response,"sources":blocks}
            if index<4: dump(out / "discovery.json",rows)
            dump(out / "runs.json",rows)
    dump(out / "blind-deliveries.json",dict(sorted(blind.items())))
    for key, item in sorted(blind.items()):
        fields = {}
        for f in FIELDS:
            match = re.search(r"(?im)^\s*[-*#\d.) ]*"+f+r"\s*[*:]+\s*(.+?)\s*$",item["answer"])
            fields[f] = match.group(1).strip(" *") if match else ""
        quote = fields["Evidence"].strip('"“”\' ')
        cited = len(quote.split())>=4 and any(quote.casefold() in b['text'].casefold() for b in item["sources"])
        evidence[key] = dict(fields=fields,fields_complete=all(fields.values()),quote_matched=cited,
                             mechanical_pass=bool(all(fields.values()) and cited),human_acceptance=None)
    dump(out / "mechanical-checks.json",evidence)
    control = []
    for cap in (2,1):
        charged = 0
        for attempt in (1,2):
            permitted = charged+1 <= cap
            returned = retrieve([p for p in pages if p["task"]=="R05"],"A") if permitted else []
            charged += int(permitted)
            control.append(dict(cap=cap,attempt=attempt,executed=permitted,passages=len(returned),credits=charged))
    dump(out / "stop-control.json",control)


if __name__ == "__main__":
    main()
