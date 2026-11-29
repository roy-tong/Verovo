"""Enumerate admissible credit redemptions in the two GS-03 public E3 packets."""
import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path


def cents(value):
    scaled=Decimal(str(value))*100
    if scaled!=scaled.to_integral_value():
        raise ValueError('Non-cent price')
    return int(scaled)


def permitted_totals(contract, invoice, state, events, cap_key):
    if any(e['outcome']!='resolved' or e['handoff'] for e in events):
        raise ValueError('GS-03 has only plainly resolved operations')
    n=len({e['operation_id'] for e in events})
    gross=n*cents(contract['units']['resolution'])
    step=cents(contract['credits']['credit_value_usd'])
    limit=min(state['opening_credit_credits'],contract['credits'][cap_key],gross//step)
    billed=cents(invoice['total'])
    allowed=[gross-k*step for k in range(limit+1)]
    return dict(currency=invoice['currency'],gross_cents=gross,invoice_cents=billed,
                maximum_eligible_credits=limit,permitted_bill_minmax_cents=[min(allowed),max(allowed)],
                invoice_minus_permitted_bill_minmax_cents=[billed-max(allowed),billed-min(allowed)],
                additional_full_redemption_assumption_bill_cents=min(allowed),
                additional_full_redemption_assumption_delta_cents=billed-min(allowed))


def bounds(directory):
    def load(name):
        return json.loads((directory/name).read_text())
    events=[json.loads(line) for line in (directory/'events.jsonl').read_text().splitlines()]
    return permitted_totals(load('contract.json'),load('invoice.json'),load('state.json'),events,'usable_credits_per_period_max')


def benchmark_overlay(protocol,destination):
    import gate2
    plan=json.loads(protocol.read_text())
    start,end=plan['base_range']
    cases,_,_=gate2.build(end)
    rows=[]
    for c in cases:
        group=c['base_group_id']
        if c['mechanism']!='E14' or not start<=int(group.rsplit('B',1)[1])<end:
            continue
        view=gate2.public_input(c,'E3')
        amounts=permitted_totals(view['contract'],view['invoice'],view['state'],view['events'],'max_credits_per_period')
        low,high=amounts['permitted_bill_minmax_cents']
        charged=amounts['invoice_cents']
        reference=cents(c['world_truth']['total_delta'])
        if charged-low!=reference:
            raise ValueError('The generator is not using full redemption')
        # For a bill within the permitted interval, no adjustment is necessary.
        breach=not low<=charged<=high
        rows.append(dict(group=group,case=c['instance_id'],evidence_level='E3',
                         original_full_use_delta_cents=reference,invoice_cents=charged,
                         permissible_bill_low_cents=low,permissible_bill_high_cents=high,
                         price_breach=breach,delta_low_if_breach_cents=charged-high if breach else None,
                         delta_high_if_breach_cents=charged-low if breach else None,
                         exact_under_public_terms=(low==high) if breach else None))
    with destination.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cases',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--baseline-protocol',type=Path)
    parser.add_argument('--overlay',type=Path)
    args=parser.parse_args()
    if bool(args.baseline_protocol)!=bool(args.overlay):
        parser.error('Supply both --baseline-protocol and --overlay')
    if args.overlay:
        benchmark_overlay(args.baseline_protocol,args.overlay)
    report={world:bounds(args.cases/world) for world in ('world_A','world_B')}
    args.output.write_text(json.dumps(report,indent=2)+'\n')
