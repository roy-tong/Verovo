"""Controlled local validation of a no-source delivery gate using archived routing decisions."""
import argparse
import hashlib
import json
from pathlib import Path

from mlx_lm import load, stream_generate


def deliver(row, generate):
    if not row["passages"]:
        return dict(status="needs_evidence", reason="no_retrieved_source",
                    requested_record="Official terms defining the identity and chargeability of a reopened operation.",
                    answer=None, answer_model_calls=0, generated_tokens=0)
    text, tokens = generate(row["prompt"])
    return dict(status="pending_delivery_check", answer=text, answer_model_calls=1, generated_tokens=tokens)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("observations","model","out"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    rows=json.loads(args.observations.read_text())
    lock=json.loads((args.observations.parent/"inputs-lock.json").read_text())
    for name in ("model.safetensors","tokenizer.json","tokenizer_config.json","config.json"):
        if hashlib.sha256((args.model/name).read_bytes()).hexdigest()!=lock[name]:
            raise ValueError("Weights or tokenizer differ from the original pilot")
    model,tok=load(str(args.model))
    limit=json.loads((args.observations.parent.parent/"protocol.json").read_text())["maximum_generated_tokens"]
    def generate(prompt):
        ids=tok.apply_chat_template([{"role":"user","content":prompt}], tokenize=True, add_generation_prompt=True)
        answer=""
        for part in stream_generate(model,tok,prompt=ids,max_tokens=limit):
            answer+=part.text
        return answer,part.generation_tokens
    outcomes=[]
    for row in rows:
        result=deliver(row,generate)
        outcomes.append(dict(id=row["id"],task=row["task"],route=row["route"],**result))
    payload=dict(source_sha256=hashlib.sha256(args.observations.read_bytes()).hexdigest(),
                 script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                 study="Post-hoc controlled replay of recorded route and retrieval. No new routing decisions.",
                 outcomes=outcomes)
    with args.out.open("x") as f:
        f.write(json.dumps(payload,indent=2,ensure_ascii=False)+"\n")


if __name__=="__main__":
    main()
