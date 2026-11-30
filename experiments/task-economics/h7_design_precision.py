"""Plan the paired-percentile decision under independent ternary task differences."""
import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import NormalDist


def binomial_probabilities(n, probability):
    return [
        math.comb(n, k) * probability**k * (1 - probability)**(n - k)
        for k in range(n + 1)
    ]


def paired_counts(n, discordance, effect):
    if discordance == 0:
        yield 0, 0, 1.0
        return
    win_share = (1 + effect / discordance) / 2
    for changed, mass in enumerate(binomial_probabilities(n, discordance)):
        for wins, conditional in enumerate(binomial_probabilities(changed, win_share)):
            yield wins, changed - wins, mass * conditional


def gate_rates(n, discordance, effect):
    rates = dict(negative=0.0, unresolved=0.0, positive=0.0)
    for wins, losses, probability in paired_counts(n, discordance, effect):
        # Bootstrap the empirical ternary distribution of this particular block.
        nonpositive = nonnegative = 0.0
        for a, b, mass in paired_counts(n, (wins + losses) / n, (wins - losses) / n):
            if a <= b:
                nonpositive += mass
            if a >= b:
                nonnegative += mass
        if nonpositive < 0.025:
            direction = "positive"
        elif nonnegative < 0.025:
            direction = "negative"
        else:
            direction = "unresolved"
        rates[direction] += probability
    assert abs(sum(rates.values()) - 1) < 1e-10
    return rates


def design_precision(path):
    tasks = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            outcomes = tasks[row["task_id"]]
            arm = row["arm"]
            if arm in outcomes:
                raise ValueError(f"Duplicate arm {arm} for task {row['task_id']}")
            hit = int(row["hit"])
            if hit not in (0, 1):
                raise ValueError(f"Expected binary hit, received {hit}")
            outcomes[arm] = hit
    differences = [arms["KEEP_A"] - arms["KEEP_B"] for arms in tasks.values()]
    wins, losses = differences.count(1), differences.count(-1)
    discordance = (wins + losses) / len(differences)
    effect = 0.03
    if discordance < effect:
        raise ValueError("Planning effect exceeds the observed discordance")
    variance = discordance - effect**2
    z = NormalDist().inv_cdf
    return dict(
        tasks=len(differences), wins=wins, losses=losses, discordance=discordance,
        assumed_effect=effect, gate_at_36=gate_rates(36, discordance, effect),
        null_gate_at_36=gate_rates(36, discordance, 0),
        precision_n=math.ceil(z(0.975)**2 * variance / effect**2),
        power80_n=math.ceil((z(0.975) + z(0.8))**2 * variance / effect**2),
        precision90_halfwidth=z(0.975) * math.sqrt(variance / 90),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outcomes", type=Path)
    print(json.dumps(design_precision(parser.parse_args().outcomes), indent=2))
