"""Three public-input baselines for the closed, structured USD billing profiles."""
from decimal import Decimal

D, N, U = 'DISCREPANCY', 'NO_DISCREPANCY', 'INSUFFICIENT_EVIDENCE'


def amount(x):
    return Decimal(str(x))


def result(label, reason, delta=None):
    cents=int(delta*100) if delta is not None else None
    return dict(existence=label,reason=reason,delta_cents=cents)


def arithmetic(payload):
    invoice=payload['invoice']
    rows=invoice['lines']
    if sum(amount(line['amount']) for line in rows)!=amount(invoice['total']):
        return result(D,'line_sum')
    for line in rows:
        if line['quantity'] is not None and line['unit_price'] is not None:
            if amount(line['quantity'])*amount(line['unit_price'])!=amount(line['amount']):
                return result(D,'line_product')
    return result(N,'invoice_balances')


def evidence_rules(payload):
    invoice=payload['invoice']
    arithmetic_check=arithmetic(payload)
    if arithmetic_check['existence']==D:
        return arithmetic_check
    c=payload.get('contract')
    if not c or c['currency']!=invoice['currency'] or c['vendor']!=invoice['vendor']:
        return result(U,'need_matching_terms')
    prices=c['units']
    terms=c.get('credits')
    lines=invoice['lines']
    service=[line for line in lines if line['unit']!='credit_adjustment']
    credit=[line for line in lines if line['unit']=='credit_adjustment']
    price_violation=any(line['unit'] not in prices or amount(line['unit_price'])!=amount(prices[line['unit']])
                        for line in service)
    applied=-sum(amount(line['amount']) for line in credit)
    cap=amount(terms['max_credits_per_period'])*amount(terms['credit_value_usd']) if terms else Decimal(0)
    known_violation=price_violation or applied>cap or bool(credit and not terms)
    events=payload.get('events')
    if events is None:
        return result(D,'unit_rate_or_credit_limit') if known_violation else result(U,'need_usage')
    # In the three fixture profiles each event belongs to the invoice period.
    # Both operation and attempt identities are scoped to the operation.
    groups={}
    for event in events:
        if event['outcome']!='resolved':
            continue
        identity=(event['operation_id'],event['attempt_id']) if c['attempt_billing'] else event['operation_id']
        groups[identity]=groups.get(identity,False) or event['handoff']
    charges=sum((amount(prices['assisted_resolution' if human else 'resolution']) for human in groups.values()),Decimal(0))
    if terms:
        balance=payload.get('state',{}).get('opening_credit_credits')
        if balance is None:
            return result(D,'unit_rate_or_credit_limit') if known_violation else result(U,'need_opening_balance')
        allowed=min(cap, amount(balance)*amount(terms['credit_value_usd']))
        if known_violation or applied>allowed or sum(amount(line['amount']) for line in service)!=charges:
            # "At most ... may be applied" does not require using every available credit.
            return result(D,'credit_or_service_breach')
        return result(N,'usage_and_credit_permitted')
    delta=amount(invoice['total'])-charges
    if delta or known_violation:
        return result(D,'recomputed_service',delta if delta else None)
    return result(N,'recomputed_service')


def abstain(payload):
    return result(U,'always_defer')


METHODS={'invoice_arithmetic':arithmetic,'always_defer':abstain,'public_evidence_rules':evidence_rules}
