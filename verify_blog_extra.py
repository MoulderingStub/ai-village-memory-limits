"""Verify supplementary cut-vs-added and equal-agent-day statistics for the blog edition."""

import csv
import gzip
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
import sys

STUDY = Path(__file__).resolve().parent
sys.path.insert(0, str(STUDY))
import reproduce  # noqa: E402

DATA = STUDY / "data"


def main():
    with gzip.open(DATA / "attempts.csv.gz", "rt", encoding="utf-8") as f:
        attempts = list(csv.DictReader(f))

    by_md = defaultdict(list)
    for r in attempts:
        by_md[(r["model"], r["date"])].append({
            "in": int(r["input_chars"]),
            "max": int(r["maximum"]),
            "out": int(r["output_chars"]),
            "pos": int(r["position_in_day"]),
        })
    for rows in by_md.values():
        rows.sort(key=lambda x: x["pos"])
        assert [x["pos"] for x in rows] == list(range(1, len(rows) + 1))

    res = {}
    for label, pred in [
        ("earlier_all", lambda m: reproduce.cohort(m) == "earlier"),
        ("earlier_excl_haiku45", lambda m: reproduce.cohort(m) == "earlier" and m != "claude-haiku-4-5-20251001"),
        ("later_all", lambda m: reproduce.cohort(m) == "later"),
    ]:
        all_days_rows = [rows for (m, _), rows in by_md.items() if pred(m)]
        cuts, adds, grew_pairs, eq_day_shares, end_in_gt_start, end_out_gt_start = [], [], [], [], [], []
        for rows in all_days_rows:
            if len(rows) < 2:
                continue
            day_grew = []
            for a, b in zip(rows, rows[1:]):
                c = a["in"] - a["out"]
                ad = b["in"] - a["out"]
                cuts.append(c)
                adds.append(ad)
                g = int(ad > c)
                grew_pairs.append(g)
                day_grew.append(g)
            eq_day_shares.append(mean(day_grew))
            end_in_gt_start.append(int(rows[-1]["in"] > rows[0]["in"]))
            end_out_gt_start.append(int(rows[-1]["out"] > rows[0]["in"]))
        all_end_out_gt_first_in = sum(rows[-1]["out"] > rows[0]["in"] for rows in all_days_rows)
        all_end_both_gt_first_in = sum(
            rows[-1]["in"] > rows[0]["in"] and rows[-1]["out"] > rows[0]["in"]
            for rows in all_days_rows
        )
        all_end_over_max = sum(rows[-1]["out"] > rows[-1]["max"] for rows in all_days_rows)
        res[label] = {
            "n_all_active_days": len(all_days_rows),
            "all_days_last_out_gt_first_in": all_end_out_gt_first_in,
            "all_days_both_last_in_and_out_gt_first_in": all_end_both_gt_first_in,
            "all_days_last_out_gt_first_in_pct": round(100 * all_end_out_gt_first_in / len(all_days_rows), 2),
            "all_days_last_out_over_max": all_end_over_max,
            "all_days_last_out_over_max_pct": round(100 * all_end_over_max / len(all_days_rows), 2),
            "n_pairs": len(cuts),
            "n_multi_rewrite_days": len(eq_day_shares),
            "median_cut": median(cuts),
            "median_added": median(adds),
            "pooled_added_gt_cut_pct": round(100 * mean(grew_pairs), 2),
            "equal_agent_day_added_gt_cut_pct": round(100 * mean(eq_day_shares), 2),
            "days_last_in_gt_first_in": sum(end_in_gt_start),
            "days_last_in_gt_first_in_pct": round(100 * mean(end_in_gt_start), 2),
            "days_last_out_gt_first_in": sum(end_out_gt_start),
            "days_last_out_gt_first_in_pct": round(100 * mean(end_out_gt_start), 2),
        }

    # Selected newest frontier models
    by_m = defaultdict(list)
    for (m, _), rows in by_md.items():
        if len(rows) < 2:
            continue
        by_m[m].append(mean(int(b["in"] > a["in"]) for a, b in zip(rows, rows[1:])))
    res["per_model_eq_day_added_gt_cut_pct"] = {
        m: {"days": len(v), "pct": round(100 * mean(v), 2)}
        for m, v in sorted(by_m.items())
    }
    haiku_nov18 = by_md[("claude-haiku-5-5", "2026-11-18")]
    res["haiku_5_5_2026_11_18"] = {
        "total_rewrites": len(haiku_nov18),
        "strictly_shorter": sum(r["out"] < r["in"] for r in haiku_nov18),
        "exact_ties": sum(r["out"] == r["in"] for r in haiku_nov18),
        "longer": sum(r["out"] > r["in"] for r in haiku_nov18),
        "over_max": sum(r["out"] > r["max"] for r in haiku_nov18),
        "first_4": haiku_nov18[:4],
        "last": haiku_nov18[-1],
    }
    luna_oct26 = by_md[("gpt-6-luna", "2026-10-26")]
    res["gpt_6_luna_2026_10_26"] = {
        "total_rewrites": len(luna_oct26),
        "strictly_shorter": sum(r["out"] < r["in"] for r in luna_oct26),
        "over_max": sum(r["out"] > r["max"] for r in luna_oct26),
        "first_in": luna_oct26[0]["in"],
        "last_in": luna_oct26[-1]["in"],
        "last_out": luna_oct26[-1]["out"],
    }
    later_no_haiku = [
        r for (m, _), rows in by_md.items()
        if reproduce.cohort(m) == "later" and m != "claude-haiku-5-5"
        for r in rows
    ]
    e2025 = {
        "claude-haiku-4-5-20251001",
        "claude-opus-4-5-20251101",
        "claude-sonnet-4-5-20250929",
        "gpt-5-2025-08-07",
        "gpt-5.1-2025-11-13",
        "gpt-5.2-2025-12-11",
    }
    r2025 = [r for (m, _), rows in by_md.items() if m in e2025 for r in rows]
    r2026_early = [
        r for (m, _), rows in by_md.items()
        if reproduce.cohort(m) == "earlier" and m not in e2025
        for r in rows
    ]
    r2026_all = [r for (m, _), rows in by_md.items() if m not in e2025 for r in rows]
    res["cohort_checks"] = {
        "later_excl_haiku55_over": sum(r["out"] > r["max"] for r in later_no_haiku),
        "later_excl_haiku55_total": len(later_no_haiku),
        "later_excl_haiku55_pct": round(100 * sum(r["out"] > r["max"] for r in later_no_haiku) / len(later_no_haiku), 2),
        "models_2025_6_over": sum(r["out"] > r["max"] for r in r2025),
        "models_2025_6_total": len(r2025),
        "models_2025_6_pct": round(100 * sum(r["out"] > r["max"] for r in r2025) / len(r2025), 2),
        "earlier_2026_claude_4_over": sum(r["out"] > r["max"] for r in r2026_early),
        "earlier_2026_claude_4_total": len(r2026_early),
        "earlier_2026_claude_4_pct": round(100 * sum(r["out"] > r["max"] for r in r2026_early) / len(r2026_early), 2),
        "all_2026_24_over": sum(r["out"] > r["max"] for r in r2026_all),
        "all_2026_24_total": len(r2026_all),
        "all_2026_24_pct": round(100 * sum(r["out"] > r["max"] for r in r2026_all) / len(r2026_all), 2),
    }
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
