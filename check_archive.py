"""Optional verification from local, licensed AI Village daily files. No network I/O."""

import argparse
import bisect
import hashlib
import io
import json
import random
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import median

import parsing as p
from reproduce import DATA, GROUPS, cohort, day_rows, read, require

try:
    from orjson import loads
except ImportError:
    loads = json.loads


def locate(inp):
    if not isinstance(inp, dict):
        return None
    roots, n = p.direct_roots(inp)
    for text in roots:
        end = text.rfind("</internal_memory>")
        tail = (
            p.MODEL_SUFFIX.sub("", text[end + len("</internal_memory>") :], count=1)
            if end >= 0
            else text
        ).strip()
        if (len(tail) >= 12000 and end >= 0 and n <= 1) or any(
            hint in (tail if len(tail) < 12000 else tail[:1400]).lower()
            for hint in p.MARKERS
        ):
            return p.rewrite_prompt(inp)
    return None


def files(root, manifest, verify):
    import zstandard

    for rec in manifest:
        path = root / rec["path"]
        if verify:
            sha = hashlib.sha256()
            with path.open("rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    sha.update(block)
            require(sha.hexdigest() == rec["sha256"], "Wrong revision: " + str(path))
        with (
            path.open("rb") as f,
            zstandard.ZstdDecompressor().stream_reader(f) as z,
            io.BufferedReader(z, 1 << 20) as stream,
        ):
            yield rec["path"].split("/")[0], path.name[:10], stream


def choose_pairs(cells):
    # Each cell contains [input UTF-16 units, record ID, reply code points, above cap].
    rng = random.Random(42)
    for key, groups in sorted(cells.items()):
        earlier = sorted(groups["earlier"], key=lambda x: x[1])
        rng.shuffle(earlier)
        later = sorted(groups["later"])
        for a in earlier:
            if not later:
                break
            pos = bisect.bisect_left(later, (a[0],))
            i = min(
                {max(0, pos - 1), min(len(later) - 1, pos)},
                key=lambda i: (abs(later[i][0] - a[0]), later[i][1]),
            )
            yield key[2], a, later.pop(i)


def features(s):
    return (
        Counter(p.words(s)),
        set(p.NUMBER_PATTERN.findall(s)),
        {v.rstrip(".,;:!?") for v in p.URL.findall(s)},
        set(p.ENTITY.findall(s)),
    )


def scores(body, output, n):
    result = []
    for i, (base, full, cut) in enumerate(
        zip(features(body), features(output), features(output[:n]))
    ):
        size = len if i else Counter.total
        result.extend((size(base), size(base & full), size(base & cut)))
    return result


def run(root, pairs=True):
    design = json.loads((DATA / "design.json").read_text())
    manifest = list(read("shards.csv"))
    days, lengths, plans, caps = [defaultdict(Counter) for _ in range(4)]
    cells = defaultdict(lambda: defaultdict(list))
    memories = {g: set() for g in GROUPS}
    flow, trace_counts = Counter(), Counter()
    found_case = False
    inputs = []
    model_by_id = {}
    for village, day, stream in files(root, manifest, True):
        print("Checking", village, day, flush=True)
        dt = date.fromisoformat(day)
        monday = (dt - timedelta(days=dt.weekday())).isoformat()
        for raw in stream:
            c = loads(raw)
            inp, resp = c["input"], c.get("output")
            model = (
                inp.get("model") or "(model unavailable)"
                if isinstance(inp, dict)
                else "(model unavailable)"
            )
            totals = days[village, day, model]
            totals["calls"] += 1
            item = locate(inp)
            text, trace, tools = p.output_fields(resp, bool(item))
            out = len(text)
            totals["visible_chars"] += out
            if not item:
                continue
            totals["raw_rewrites"] += 1
            if (isinstance(resp, dict) and resp.get("error")) or (
                not text and not tools
            ):
                flow["empty/error"] += 1
                continue
            if tools or out < 1000:
                flow["tool_calls" if tools else "len<1000"] += 1
                continue
            totals["usable_rewrites"] += 1
            totals["rewrite_chars"] += out
            inst, prior, _ = item
            shape, aim, cap = p.instruction_shape(inst)
            if cap is None:
                flow["no_explicit_char_cap"] += 1
                continue
            shape_hash = hashlib.sha256(shape.encode()).hexdigest()
            require(shape_hash == design["template_hash"], "Unexpected directive")
            flow["included"] += 1
            totals["capped"] += 1
            totals["above"] += out > cap
            totals["above_utf16"] += p.utf16(text) > cap
            caps[aim, cap].update(count=1, above=int(out > cap))
            if village == "main-village":
                lengths[model].update(
                    too_short=int(out < 7500),
                    in_range=int(7500 <= out <= cap),
                    too_long=int(out > cap),
                )
            if c["id"] == design["case"]["call_id"]:
                require(
                    hashlib.sha256(raw.rstrip(b"\r\n")).hexdigest()
                    == design["case"]["source_sha256"],
                    "Case hash",
                )
                require((aim, cap, out) == (40000, 45000, 132631), "Case lengths")
                require(
                    len(p.WRAPPER.sub("", prior).strip())
                    == design["case"]["input_chars"],
                    "Opening input length",
                )
                found_case = True
            family = p.family_of(model)
            if family in p.FAMILIES:
                trace_counts["six_family_n"] += 1
                if trace:
                    trace_counts["export_available"] += 1
                    plan = p.select_plan(
                        p.strict_plans(trace, cap, p.find_plans(trace))
                    )
                    if plan and plan["unit"] == "chars" and plan["hi"] <= cap:
                        plans[family].update(
                            within_max_plan=1, output_above_max=int(out > cap)
                        )
                        if plan["kind"] == "target":
                            trace_counts.update(
                                target_only_n=1, target_only_over=int(out > cap)
                            )
            group = {
                "deepseek/deepseek-v3.2": "earlier",
                "deepseek/deepseek-v4.1-flash": "later",
            }.get(model, cohort(model))
            if village == "main-village" and cohort(model) and prior:
                body = p.WRAPPER.sub("", prior).strip()
                inputs.append(
                    (
                        c["created_at"],
                        c["id"],
                        c["agent_id"],
                        hashlib.sha256(body.encode()).digest(),
                        model,
                        day,
                        len(body),
                        cap,
                        out,
                    )
                )
            if group and prior and pairs:
                model_by_id[c["id"]] = (model, cap)
                body = p.WRAPPER.sub("", prior).strip()
                n = p.utf16(body)
                if n:
                    memories[group].add(hashlib.sha256(body.encode()).digest())
                    bucket = (
                        "<0.8"
                        if n / cap < 0.8
                        else "0.8-1.2"
                        if n / cap <= 1.2
                        else ">1.2"
                    )
                    key = (village, monday, family, cap, shape_hash, n // 2000, bucket)
                    cells[key][group].append((n, c["id"], out, int(out > cap)))
    require(found_case and flow == design["eligibility"], "Eligibility or example")
    require(days == dict(day_rows()), "Model-day counts")
    require(
        all(design["plan_detail"][k] == v for k, v in trace_counts.items()),
        "Plan coverage",
    )
    for file, source, keys in [
        ("lengths.csv", lengths, ["model"]),
        ("plans.csv", plans, ["family"]),
        ("limits.csv", caps, ["aim", "maximum"]),
    ]:
        wanted = {}
        for r in read(file):
            k = (
                r.pop(keys[0])
                if len(keys) == 1
                else tuple(int(r.pop(key)) for key in keys)
            )
            wanted[k] = Counter({k: int(v) for k, v in r.items()})
        require(wanted == source, file)
    seen, daily, actual = Counter(), Counter(), Counter()
    for _, _, agent, h, model, day, n, cap, out in sorted(inputs):
        seen[agent, h] += 1
        daily[agent, day] += 1
        actual[(model, day, n, cap, out, seen[agent, h], daily[agent, day])] += 1
    wanted = Counter()
    for row in read("attempts.csv.gz"):
        model, day = row.pop("model"), row.pop("date")
        wanted[(model, day, *map(int, row.values()))] += 1
    require(actual == wanted, "First attempts, memory lengths or excess")
    if not pairs:
        return
    require(not memories["earlier"] & memories["later"], "Unexpected shared input")
    matches = list(choose_pairs(cells))
    require(
        median(abs(a[0] - b[0]) for _, a, b in matches)
        == design["match_details"]["median_abs_input_difference"],
        "Pair input difference",
    )
    require(
        median(b[2] - a[2] for _, a, b in matches)
        == design["match_details"]["output_median_difference"],
        "Pair output difference",
    )
    cross = defaultdict(Counter)
    for family, a, b in matches:
        cross[family].update(n_pairs=1, earlier_above=a[3], later_above=b[3])
    for r in read("matched.csv"):
        family = r.pop("family")
        require(cross.pop(family) == Counter({k: int(v) for k, v in r.items()}), family)
    require(not cross, "Extra matched family")
    for (_, a, b), pair_row in zip(matches, read("pair_lengths.csv.gz"), strict=True):
        model_a, cap = model_by_id[a[1]]
        model_b, _ = model_by_id[b[1]]
        require(
            tuple(map(str, (model_a, model_b, a[0], b[0], cap, a[2], b[2])))
            == tuple(pair_row.values()),
            "Matched lengths",
        )
    selected = {v[1]: min(a[2], b[2]) for _, a, b in matches for v in (a, b)}
    totals = {}
    for village, day, stream in files(root, manifest, False):
        if village != "main-village":
            continue
        for raw in stream:
            if raw.startswith(b'{"id":"') and raw[7:43].decode() not in selected:
                continue
            c = loads(raw)
            uid = c["id"]
            if uid in selected:
                body = p.WRAPPER.sub("", locate(c["input"])[1]).strip()
                text = p.output_fields(c["output"], False)[0]
                totals[uid] = scores(body, text, selected[uid])
    require(len(totals) == 2 * len(matches), "Missing paired record")
    expected = Counter(tuple(map(int, r.values())) for r in read("retention.csv.gz"))
    observed = Counter(
        (min(a[2], b[2]), *totals[a[1]], *totals[b[1]]) for _, a, b in matches
    )
    require(expected == observed, "Paired hit counts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root", type=Path, help="Snapshot directory containing both village folders"
    )
    parser.add_argument(
        "--skip-pairs", action="store_true", help="Skip matching and the second read"
    )
    opt = parser.parse_args()
    run(opt.root, not opt.skip_pairs)
    print("Selected archive checks passed.")
