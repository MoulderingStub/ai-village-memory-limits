"""Verify supplementary statistics derived solely from the study's existing CSV tables."""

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


def read_csv(name):
    fn = gzip.open if name.endswith(".gz") else open
    with fn(DATA / name, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    base = reproduce.calculate()
    attempts = read_csv("attempts.csv.gz")
    mdays = {
        (r["model"], r["date"]): {
            k: int(r[k])
            for k in ("calls", "visible_chars", "rewrite_chars", "capped", "above")
        }
        for r in read_csv("model_days.csv")
        if r["village"] == "main-village" and "2026-10-07" <= r["date"] <= "2026-12-09"
    }

    by_md = defaultdict(list)
    by_group = defaultdict(list)
    for r in attempts:
        rec = {
            "model": r["model"],
            "date": r["date"],
            "in": int(r["input_chars"]),
            "max": int(r["maximum"]),
            "out": int(r["output_chars"]),
            "pos": int(r["position_in_day"]),
            "att": int(r["attempt_for_input"]),
        }
        g = reproduce.cohort(rec["model"])
        by_group[g].append(rec)
        by_md[(rec["model"], rec["date"])].append(rec)

    for k, rows in by_md.items():
        rows.sort(key=lambda x: x["pos"])
        assert [x["pos"] for x in rows] == list(range(1, len(rows) + 1)), f"Non-sequential {k}"

    out = {
        "agent_days": {},
        "consecutive": {},
        "haiku_55_nov18": {},
        "input_bands": {},
        "same_day_ratchet_60k_70k": {},
        "within_model_60k_70k": {},
        "within_model_first_day_60k_70k": {},
        "matched_sensitivity": {},
        "saved_asymmetry": {},
    }

    # Verify Nov 18 Haiku 5.5 sequence
    h18 = by_md[("claude-haiku-5-5", "2026-11-18")]
    h18_md = mdays[("claude-haiku-5-5", "2026-11-18")]
    out["haiku_55_nov18"] = {
        "total_rewrites": len(h18),
        "total_above": h18_md["above"],
        "total_calls": h18_md["calls"],
        "visible_text_share_pct": round(100 * h18_md["rewrite_chars"] / h18_md["visible_chars"], 2),
        "steps": [h18[0], h18[1], h18[2], h18[3], h18[-1]],
        "added_after_1": h18[1]["in"] - h18[0]["out"],
        "added_after_2": h18[2]["in"] - h18[1]["out"],
        "added_after_3": h18[3]["in"] - h18[2]["out"],
    }

    for g in ("earlier", "later"):
        rows = by_group[g]
        day_counts = [len(v) for (m, _), v in by_md.items() if reproduce.cohort(m) == g]
        out["agent_days"][g] = {
            "n_attempts": len(rows),
            "n_agent_days": len(day_counts),
            "mean_per_day": round(mean(day_counts), 2),
            "median_per_day": median(day_counts),
            "max_per_day": max(day_counts),
            "min_input": min(r["in"] for r in rows),
            "below_60k_inputs": sum(r["in"] < 60000 for r in rows),
            "median_input": median(r["in"] for r in rows),
            "median_output": median(r["out"] for r in rows),
            "max_output": max(r["out"] for r in rows),
            "outputs_over_100k": sum(r["out"] > 100000 for r in rows),
            "median_out_over_in_pct": round(100 * median(r["out"] / r["in"] for r in rows), 2),
        }

        buckets = defaultdict(list)
        for (m, _), v in by_md.items():
            if reproduce.cohort(m) != g:
                continue
            for a, b in zip(v, v[1:]):
                band = "below" if a["out"] < 7500 else ("above" if a["out"] > a["max"] else "in_range")
                buckets[band].append((a, b))

        out["consecutive"][g] = {}
        for band, pairs in buckets.items():
            out["consecutive"][g][band] = {
                "n_pairs": len(pairs),
                "next_in_ge_prev_out": sum(b["in"] >= a["out"] for a, b in pairs),
                "next_in_gt_prev_in": sum(b["in"] > a["in"] for a, b in pairs),
                "med_prev_in": median(a["in"] for a, b in pairs),
                "med_prev_out": median(a["out"] for a, b in pairs),
                "med_next_in": median(b["in"] for a, b in pairs),
                "med_headroom": median(b["in"] - a["out"] for a, b in pairs),
                "med_growth": median(b["in"] - a["in"] for a, b in pairs),
            }

        big = [
            (a, b)
            for (m, _), v in by_md.items()
            if reproduce.cohort(m) == g
            for a, b in zip(v, v[1:])
            if a["out"] >= 80000
        ]
        if big:
            out["consecutive"][g]["prev_out_ge_80k"] = {
                "n_pairs": len(big),
                "next_in_ge_prev_out": sum(b["in"] >= a["out"] for a, b in big),
                "next_in_ge_80k": sum(b["in"] >= 80000 for a, b in big),
            }

    # Within-model 60k-70k (handling right-censoring!)
    wm = defaultdict(lambda: {"in": [], "over": []})
    for (m, _), rows in by_md.items():
        for i, r in enumerate(rows):
            if not (60000 <= r["in"] < 70000) or r["out"] < 7500:
                continue
            band = "over" if r["out"] > r["max"] else "in"
            has_next = i + 1 < len(rows)
            wm[m][band].append({
                "has_next": has_next,
                "rem": len(rows) - 1 - i,
                "hd": (rows[i + 1]["in"] - r["out"]) if has_next else None,
            })

    wm_models = {}
    for m, d in sorted(wm.items()):
        if len(d["in"]) >= 10 and len(d["over"]) >= 10:
            wm_models[m] = {
                "n_in": len(d["in"]),
                "n_over": len(d["over"]),
                "hd_in": median(x["hd"] for x in d["in"] if x["hd"] is not None),
                "hd_over": median(x["hd"] for x in d["over"] if x["hd"] is not None),
                "next_pct_in": round(100 * mean(x["has_next"] for x in d["in"]), 2),
                "next_pct_over": round(100 * mean(x["has_next"] for x in d["over"]), 2),
                "rem_in": median(x["rem"] for x in d["in"]),
                "rem_over": median(x["rem"] for x in d["over"]),
            }
    out["within_model_60k_70k"] = {
        "n_models": len(wm_models),
        "smaller_headroom": sum(v["hd_over"] < v["hd_in"] for v in wm_models.values()),
        "higher_next_pct": sum(v["next_pct_over"] > v["next_pct_in"] for v in wm_models.values()),
        "higher_rem_today": sum(v["rem_over"] > v["rem_in"] for v in wm_models.values()),
        "both_higher_next_and_rem": sum(
            v["next_pct_over"] > v["next_pct_in"] and v["rem_over"] > v["rem_in"]
            for v in wm_models.values()
        ),
        "models": wm_models,
    }

    # Same-(model, date) paired ratchet check on 60k-70k inputs
    paired_days = []
    for (m, d), rows in sorted(by_md.items()):
        in_g, ov_g = [], []
        for a, b in zip(rows, rows[1:]):
            if not (60000 <= a["in"] < 70000) or a["out"] < 7500:
                continue
            if a["out"] > a["max"]:
                ov_g.append(b["in"] - a["in"])
            else:
                in_g.append(b["in"] - a["in"])
        if in_g and ov_g:
            paired_days.append((m, d, median(in_g), median(ov_g)))
    out["same_day_ratchet_60k_70k"] = {
        "n_days": len(paired_days),
        "over_gt_in_days": sum(x[3] > x[2] for x in paired_days),
        "over_gt_in_pct": round(100 * sum(x[3] > x[2] for x in paired_days) / len(paired_days), 2),
        "med_growth_in_range": median(x[2] for x in paired_days),
        "med_growth_overlong": median(x[3] for x in paired_days),
        "med_within_day_diff": median(x[3] - x[2] for x in paired_days),
    }

    # Within-model first-rewrite-of-day (pos==1 in 60k-70k, >=5 days each)
    fd_models = {}
    for m in sorted({k[0] for k in by_md}):
        fit_d, ov_d = [], []
        for (mod, day), rows in by_md.items():
            if mod != m:
                continue
            r0 = rows[0]
            if not (60000 <= r0["in"] < 70000) or r0["out"] < 7500:
                continue
            md = mdays[(mod, day)]
            rec = {
                "rew": len(rows),
                "cpr": md["calls"] / md["capped"],
                "vis_share": 100 * md["rewrite_chars"] / md["visible_chars"],
                "hd": (rows[1]["in"] - r0["out"]) if len(rows) >= 2 else None,
            }
            (ov_d if r0["out"] > r0["max"] else fit_d).append(rec)
        if len(fit_d) >= 5 and len(ov_d) >= 5:
            fd_models[m] = {
                "n_fit": len(fit_d),
                "n_over": len(ov_d),
                "rew_fit": median(x["rew"] for x in fit_d),
                "rew_over": median(x["rew"] for x in ov_d),
                "cpr_fit": round(median(x["cpr"] for x in fit_d), 1),
                "cpr_over": round(median(x["cpr"] for x in ov_d), 1),
                "vis_fit": round(median(x["vis_share"] for x in fit_d), 1),
                "vis_over": round(median(x["vis_share"] for x in ov_d), 1),
                "hd_fit": median(x["hd"] for x in fit_d if x["hd"] is not None),
                "hd_over": median(x["hd"] for x in ov_d if x["hd"] is not None),
            }
    out["within_model_first_day_60k_70k"] = {
        "n_models": len(fd_models),
        "smaller_headroom": sum(v["hd_over"] < v["hd_fit"] for v in fd_models.values()),
        "higher_vis_share": sum(v["vis_over"] > v["vis_fit"] for v in fd_models.values()),
        "fewer_calls_per_rewrite": sum(v["cpr_over"] < v["cpr_fit"] for v in fd_models.values()),
        "more_rewrites_day": sum(v["rew_over"] > v["rew_fit"] for v in fd_models.values()),
        "models": fd_models,
    }

    # Input bands
    bands = [
        ("under_65k", 0, 65000),
        ("65k_75k", 65000, 75000),
        ("75k_90k", 75000, 90000),
        ("90k_120k", 90000, 120000),
        ("120k_plus", 120000, 10_000_000),
    ]
    for label, lo, hi in bands:
        out["input_bands"][label] = {}
        for gname, pred in [
            ("earlier_all", lambda r: reproduce.cohort(r["model"]) == "earlier"),
            ("earlier_excl_haiku45", lambda r: reproduce.cohort(r["model"]) == "earlier" and r["model"] != "claude-haiku-4-5-20251001"),
            ("later_all", lambda r: reproduce.cohort(r["model"]) == "later"),
        ]:
            sub = [r for r in by_group["earlier"] + by_group["later"] if pred(r) and lo <= r["in"] < hi]
            if not sub:
                out["input_bands"][label][gname] = {"n": 0}
                continue
            over = sum(r["out"] > r["max"] for r in sub)
            out["input_bands"][label][gname] = {
                "n": len(sub),
                "above": over,
                "above_pct": round(100 * over / len(sub), 2),
                "med_in": median(r["in"] for r in sub),
                "med_out": median(r["out"] for r in sub),
                "med_out_over_in_pct": round(100 * median(r["out"] / r["in"] for r in sub), 2),
            }

    # Matched-pair sensitivity checks
    pl = read_csv("pair_lengths.csv.gz")
    ret = read_csv("retention.csv.gz")
    for label, pred in [
        ("all", lambda p: True),
        ("excl_haiku45", lambda p: p["earlier_model"] != "claude-haiku-4-5-20251001"),
        ("claude_only", lambda p: p["earlier_model"].startswith("claude-")),
        ("gpt_only", lambda p: p["earlier_model"].startswith("gpt-")),
        ("earlier_in_later_above", lambda p: 7500 <= int(p["earlier_output"]) <= int(p["maximum"]) and int(p["later_output"]) > int(p["maximum"])),
    ]:
        diffs = defaultdict(list)
        dlens = []
        n = 0
        for p, r in zip(pl, ret, strict=True):
            if not pred(p):
                continue
            n += 1
            dlens.append(int(p["later_output"]) - int(p["earlier_output"]))
            for feat in ("lexical", "number", "url", "entity"):
                ei, ef, ep = int(r[f"earlier_{feat}_input_count"]), int(r[f"earlier_{feat}_full_hits"]), int(r[f"earlier_{feat}_prefix_hits"])
                li, lf, lp = int(r[f"later_{feat}_input_count"]), int(r[f"later_{feat}_full_hits"]), int(r[f"later_{feat}_prefix_hits"])
                if ei and li:
                    diffs[feat].append((lf / li - ef / ei, lp / li - ep / ei))
        out["matched_sensitivity"][label] = {
            "n_pairs": n,
            "median_output_diff": median(dlens),
            "features": {
                feat: {
                    "n": len(v),
                    "full_pp": round(100 * median(a for a, b in v), 2),
                    "prefix_pp": round(100 * median(b for a, b in v), 2),
                }
                for feat, v in diffs.items()
            },
        }

    sv = read_csv("saved_versions.csv")
    ls = read_csv("length_sample.csv")
    sv_above = [r for r in sv if int(r["reply_chars"]) > int(r["maximum"])]
    sv_below = [r for r in sv if int(r["reply_chars"]) < 7500]
    sv_in = [r for r in sv if 7500 <= int(r["reply_chars"]) <= int(r["maximum"])]
    out["saved_asymmetry"] = {
        "replay_above_n": len(sv_above),
        "replay_above_exact": sum(r["reply_sha256"] == r["memory_sha256"] for r in sv_above),
        "replay_above_truncated_to_max": sum(int(r["memory_chars"]) <= int(r["maximum"]) for r in sv_above),
        "replay_above_within_30c_of_reply": sum(r["reply_sha256"] != r["memory_sha256"] and abs(int(r["memory_chars"]) - int(r["reply_chars"])) <= 30 for r in sv_above),
        "replay_above_kept_prior_input": sum(int(r["memory_chars"]) == int(r["input_chars"]) for r in sv_above),
        "replay_in_range_n": len(sv_in),
        "replay_in_range_exact": sum(r["reply_sha256"] == r["memory_sha256"] for r in sv_in),
        "replay_below_n": len(sv_below),
        "replay_below_exact": sum(r["reply_sha256"] == r["memory_sha256"] for r in sv_below),
        "replay_below_exact_prior_input_len": sum(int(r["memory_chars"]) == int(r["input_chars"]) for r in sv_below),
        "replay_below_within_25c_prior_input": sum(abs(int(r["memory_chars"]) - int(r["input_chars"])) <= 25 for r in sv_below),
        "length_sample_n": len(ls),
        "length_sample_both_lengths": base["time_length_sample"]["both_lengths"],
        "length_sample_truncated_to_max": sum(int(r["memory_chars"]) <= int(r["maximum"]) for r in ls),
    }

    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
