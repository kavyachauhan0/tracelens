"""Synthetic ground truth is used only by evaluation, never by the agent."""
import csv
from dataclasses import dataclass
from pathlib import Path
import random


@dataclass
class Scenario:
    name: str
    path: Path
    question: str
    metric: str
    cause_column: str | None
    cause_value: str | None
    note: str


def generate(directory: Path, seed=42) -> list[Scenario]:
    directory.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    specs = [
        ("sales", "revenue", ["period", "territory", "promotion"], "territory", "south", "A southern-region drop; promotion is correlated with the affected segment."),
        ("activity", "active_minutes", ["device", "release", "acquisition"], "release", "v2", "A release effect; acquisition source is a distractor."),
        ("operations", "duration_hours", ["day_type", "color_label", "machine"], "machine", "legacy", "A slower machine; unrelated label and calendar dimensions."),
        ("confounded", "resolution_hours", ["queue", "week", "severity"], "severity", "high", "Queue is confounded with severity; within-severity queue effects are zero."),
        ("small_segment", "cost", ["period", "segment", "route"], None, None, "Two noisy VIP observations; no planted population effect."),
        ("null", "score", ["cohort", "window", "channel"], None, None, "Balanced groups with identical outcome distributions; no planted effect."),
    ]
    scenarios = []
    for name, metric, dimensions, cause, value, note in specs:
        rows = []
        for i in range(320):
            before = i < 160
            if name == "sales":
                region = "south" if i % 2 else "north"
                row = {"period": "before" if before else "after", "territory": region,
                       "promotion": "discount" if region == "south" and not before else "standard"}
                outcome = 100 - (35 if region == "south" and not before else 0) + rng.uniform(-2, 2)
            elif name == "activity":
                release = "v2" if i % 2 else "v1"
                row = {"device": "mobile" if i % 4 < 2 else "desktop", "release": release,
                       "acquisition": "paid" if i % 5 else "organic"}
                outcome = 50 - (18 if release == "v2" else 0) + rng.uniform(-1, 1)
            elif name == "operations":
                machine = "legacy" if i % 3 == 0 else "modern"
                row = {"day_type": "weekday" if i % 2 else "weekend", "color_label": "blue" if i % 5 else "green", "machine": machine}
                outcome = 5 + (4 if machine == "legacy" else 0) + rng.uniform(-.2, .2)
            elif name == "confounded":
                severity = "high" if i % 10 < 5 else "low"
                row = {"queue": "B" if i % 10 < 4 or i % 10 == 5 else "A",
                       "week": "w1" if before else "w2", "severity": severity}
                outcome = 20.5 if severity == "high" else 2.5
            elif name == "small_segment":
                row = {"period": "before" if before else "after", "segment": "vip" if i < 2 else "regular", "route": "A" if i % 2 else "B"}
                outcome = (100.5 if i < 2 else 10.5) + rng.uniform(-.1, .1)
            else:
                row = {"cohort": "A" if i % 2 else "B", "window": "first" if before else "second", "channel": "x" if i % 4 < 2 else "y"}
                outcome = 10.5 + (i // 8) % 4
            rows.append({metric: round(outcome, 4), **row})
        path = directory / f"{name}.csv"
        with path.open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=[metric, *dimensions])
            writer.writeheader(); writer.writerows(rows)
        scenarios.append(Scenario(name, path,
            f"What explains the differences in {metric}? Compare alternative explanations, time windows and possible confounding; report no supported driver if the data is insufficient.",
            metric, cause, value, note))
    return scenarios
