"""Offline reproduction of the published summary statistics. Python 3.10+."""

import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import mean, median

from status_check import analyze, followup, paired_snapshot

DATA = Path(__file__).resolve().parent / "data"
START, END = "2026-10-07", "2026-12-09"
GROUPS = ("earlier", "later")
FEATURES = ("lexical", "number", "url", "entity")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def cohort(model):
    m = re.match(r"^claude-(?:haiku|opus|sonnet|fable)-([45])(?:-|$)", model)
    if m:
        return GROUPS[int(m[1]) - 4]
    m = re.match(r"^gpt-(\d+)(?:\.(\d+))?(?:-|$)", model)
    if m:
        v = int(m[1]), int(m[2] or 0)
        if (5, 0) <= v <= (5, 2):
            return GROUPS[0]
        if v >= (5, 4):
            return GROUPS[1]
    return None


def read(file):
    fn = gzip.open if file.endswith(".gz") else open
    with fn(DATA / file, "rt", encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def day_rows():
    for raw in read("model_days.csv"):
        key = tuple(raw.pop(k) for k in ("village", "date", "model"))
        yield key, Counter({k: int(n) for k, n in raw.items()})


def pct(a, b):
    return round(100 * a / b, 4)


def counts(row, group, feature):
    return [
        int(row[f"{group}_{feature}_{k}"])
        for k in ("input_count", "full_hits", "prefix_hits")
    ]


def recall():
    # Each row is one earlier/later pair. A hit cannot exceed its original count.
    diffs = defaultdict(list)
    pairs = 0
    for row in read("retention.csv.gz"):
        pairs += 1
        for feature in FEATURES:
            e, l = (counts(row, group, feature) for group in GROUPS)
            for n, full, prefix in (e, l):
                require(0 <= full <= n and 0 <= prefix <= n, "Invalid hit count")
            if e[0] and l[0]:
                diffs[feature].append([l[i] / l[0] - e[i] / e[0] for i in (1, 2)])
    return pairs, {
        k: {
            "pairs": len(v),
            "full_pp": round(100 * median(a for a, b in v), 6),
            "prefix_pp": round(100 * median(b for a, b in v), 6),
        }
        for k, v in diffs.items()
    }


def attempt_summary(rows, totals):
    """Compute the excess inside each attempt before pooling across attempts."""

    def above(r):
        return r["output_chars"] > r["maximum"]

    def series(sample):
        over = sum(map(above, sample))
        return [over, len(sample), pct(over, len(sample))]

    require(len(rows) == totals["capped"], "Attempt total")
    require(
        sum(x["output_chars"] for x in rows) == totals["rewrite_chars"],
        "Output character total",
    )
    require(sum(map(above, rows)) == totals["above"], "Exceedance total")
    require(
        all(x["input_chars"] > x["maximum"] for x in rows), "Nonpositive required cut"
    )
    excess = sum(max(0, x["output_chars"] - x["maximum"]) for x in rows)
    first_by_input = [x for x in rows if x["attempt_for_input"] == 1]
    first_by_date = [x for x in rows if x["position_in_day"] == 1]
    return {
        "excess_chars": excess,
        "excess_share": pct(excess, totals["visible_chars"]),
        "shortened": sum(x["output_chars"] < x["input_chars"] for x in rows),
        "median_required_cut_completed_pct": round(
            100
            * median(
                (x["input_chars"] - x["output_chars"])
                / (x["input_chars"] - x["maximum"])
                for x in rows
            ),
            4,
        ),
        "first_for_input": series(first_by_input),
        "first_per_agent_date": series(first_by_date),
        "exact_repeat_chars": sum(
            x["output_chars"] for x in rows if x["attempt_for_input"] > 1
        ),
    }


def numeric_attempts():
    by_group = defaultdict(list)
    daily = defaultdict(Counter)
    for row in read("attempts.csv.gz"):
        key = ("main-village", row.pop("date"), row.pop("model"))
        a = {k: int(v) for k, v in row.items()}
        require(
            a["attempt_for_input"] >= 1 and a["position_in_day"] >= 1, "Attempt order"
        )
        by_group[cohort(key[2])].append(a)
        daily[key].update(
            capped=1,
            rewrite_chars=a["output_chars"],
            above=int(a["output_chars"] > a["maximum"]),
        )
    for key, d in day_rows():
        if key in daily:
            require(
                all(d[k] == v for k, v in daily.pop(key).items()),
                "Bad daily input totals",
            )
    require(not daily, "Unexpected model or day")
    return by_group


def paired_lengths():
    gaps, differences = [], []
    outcomes = defaultdict(Counter)
    for row, hits in zip(
        read("pair_lengths.csv.gz"), read("retention.csv.gz"), strict=True
    ):
        a, b = (int(row[x + "_output"]) for x in GROUPS)
        cap = int(row["maximum"])
        require(min(a, b) == int(hits["prefix_characters"]), "Wrong prefix length")
        gaps.append(
            abs(int(row["earlier_input_utf16"]) - int(row["later_input_utf16"]))
        )
        differences.append(b - a)
        family = row["earlier_model"].split("-")[0].split("/")[0]
        outcomes[family].update(
            n_pairs=1, earlier_above=int(a > cap), later_above=int(b > cap)
        )
    for r in read("matched.csv"):
        family = r.pop("family")
        require(
            outcomes.pop(family) == Counter({k: int(v) for k, v in r.items()}),
            "Matched denominators",
        )
    require(not outcomes, "Unknown pair stratum")
    return {
        "median_abs_input_difference": median(gaps),
        "output_median_difference": median(differences),
    }


def length_breakdown(a, b, c):
    total = a + b + c
    return {
        "attempts": total,
        "too_short": a,
        "in_range": b,
        "too_long": c,
        "below_pct": pct(a, total),
        "in_range_pct": pct(b, total),
        "above_pct": pct(c, total),
    }


def calculate():
    design = json.loads((DATA / "design.json").read_text(encoding="utf-8"))
    all_rows = dict(day_rows())
    dates = {(v, d) for v, d, _ in all_rows}
    require(
        len(dates) == len(list(read("shards.csv"))) == 101, "Unexpected shard count"
    )
    overall = Counter()
    main, week, days, split = (
        defaultdict(Counter),
        defaultdict(Counter),
        defaultdict(Counter),
        defaultdict(Counter),
    )
    villages = defaultdict(Counter)
    for (v, day, model), stats in all_rows.items():
        overall.update(stats)
        villages[v].update(stats)
        group = cohort(model)
        if group is None or not START <= day <= END:
            continue
        if v != "main-village":
            require(
                group != "earlier" or not stats["capped"],
                "Unexpected Open Chat comparator",
            )
            continue
        d = date.fromisoformat(day)
        monday = d - timedelta(days=d.weekday())
        week[monday, group].update(stats)
        main[model].update(stats)
        days[day, group].update(stats)
        split[model.split("-")[0], group].update(stats)
    require(
        sum(design["eligibility"].values()) == overall["raw_rewrites"], "Screen counts"
    )
    require(design["eligibility"]["included"] == overall["capped"], "Eligible counts")
    limits = list(read("limits.csv"))
    require(sum(int(r["count"]) for r in limits) == overall["capped"], "Limit counts")
    require(
        sum(int(r["above"]) for r in limits) == overall["above"], "Limit exceedances"
    )
    lengths = {r["model"]: r for r in read("lengths.csv")}
    cap = max(int(r["maximum"]) for r in limits)
    results = {
        "archive": dict(overall),
        "villages": dict(villages),
        "observation_days": Counter(v for v, d in dates),
        "maximum_cap": cap,
    }
    attempts = numeric_attempts()
    results["length_bands"] = {}
    results["pair_lengths"] = paired_lengths()
    require(
        all(
            v == design["match_details"][k] for k, v in results["pair_lengths"].items()
        ),
        "Pair medians",
    )
    for g in GROUPS:
        models = {k: s for k, s in main.items() if cohort(k) == g and s["capped"]}
        totals = Counter()
        for model, s in models.items():
            totals.update(s)
            b = lengths[model]
            require(int(b["too_long"]) == s["above"], "Limit mismatch: " + model)
            require(
                sum(int(b[f]) for f in ("too_short", "in_range", "too_long"))
                == s["capped"],
                model,
            )
        t = totals
        require(t["usable_rewrites"] == t["capped"], "Rewrite/cap denominator mismatch")
        for name in sorted(models):
            results["length_bands"][name] = length_breakdown(
                *(int(lengths[name][k]) for k in ("too_short", "in_range", "too_long"))
            )
        lo = sum(int(lengths[m]["too_short"]) for m in models)
        bound = max(0, t["rewrite_chars"] - t["capped"] * cap)
        results[g] = dict(
            t,
            **attempt_summary(attempts[g], t),
            length_bands=length_breakdown(
                lo, t["capped"] - lo - t["above"], t["above"]
            ),
            versions=len(models),
            too_short=lo,
            in_range=t["capped"] - lo - t["above"],
            call_share=pct(t["capped"], t["calls"]),
            visible_share=pct(t["rewrite_chars"], t["visible_chars"]),
            exceed_pct=pct(t["above"], t["capped"]),
            lower_bound_chars=bound,
            lower_bound_share=pct(bound, t["visible_chars"]),
            equal_version_pct=round(
                100 * mean(s["above"] / s["capped"] for s in models.values()), 4
            ),
            smallest_version_output_share=min(
                pct(s["rewrite_chars"], s["visible_chars"]) for s in models.values()
            ),
            min_share_dropping_one_version=min(
                pct(
                    t["rewrite_chars"] - s["rewrite_chars"],
                    t["visible_chars"] - s["visible_chars"],
                )
                for s in models.values()
            ),
        )

    def compact(s):
        return [s["above"], s["capped"], pct(s["above"], s["capped"])]

    results["by_version"] = {k: compact(v) for k, v in main.items() if v["capped"]}
    results["by_family"] = {f + " " + g: compact(v) for (f, g), v in split.items()}
    results["weeks"] = {
        str(d): [compact(week[d, g]) for g in GROUPS]
        for d in sorted({d for d, g in week})
        if all(week[d, g]["capped"] for g in GROUPS)
    }
    results["weeks_later_higher"] = sum(
        a[2] < b[2] for a, b in results["weeks"].values()
    )
    for first, last in [(START, "2026-10-14"), ("2026-12-01", END)]:
        results[first] = [
            compact(
                sum(
                    (
                        s
                        for (d, g), s in days.items()
                        if first <= d <= last and g == group
                    ),
                    Counter(),
                )
            )
            for group in GROUPS
        ]
    matches = list(read("matched.csv"))
    count = sum(int(r["n_pairs"]) for r in matches)
    results["matched"] = {
        g: [sum(int(r[g + "_above"]) for r in matches), count] for g in GROUPS
    }
    n, retention = recall()
    require(count == n, "Pair count mismatch")
    results["retention"] = retention
    plans = list(read("plans.csv"))
    a, b = [
        sum(int(row[f]) for row in plans)
        for f in ("output_above_max", "within_max_plan")
    ]
    require(
        (a, b)
        == (
            design["plan_detail"]["out_over"],
            design["plan_detail"]["eligible_numeric"],
        ),
        "Plan totals",
    )
    results["status_checks"] = analyze()
    results["followup"] = followup()
    results["time_length_sample"] = paired_snapshot()
    results["with_a_plan"] = [a, b, pct(a, b)]
    return results


if __name__ == "__main__":
    print(json.dumps(calculate(), indent=2, sort_keys=True))
