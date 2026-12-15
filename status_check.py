"""Recompute the small status and persistence checks without any memory text."""

import csv
import hashlib
import random
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"


def check(val, msg):
    if not val:
        raise ValueError(msg)


def table(name):
    with (DATA / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def public_time(value):
    # Support UTC "Z" timestamps on Python 3.10.
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def resolve(v):
    if not v:
        return "unclear"
    return "ambiguous" if len(v) > 1 else next(iter(v))


def analyze():
    cases = table("saved_versions.csv")
    sizes = Counter(
        "40k_60k"
        if int(r["input_chars"]) < 60000
        else "60k_90k"
        if int(r["input_chars"]) < 90000
        else "90k_or_more"
        for r in cases
    )
    villages = Counter(r["village"] for r in cases)
    labels = table("masked_labels.csv")
    check(len(cases) == len({r["row_sha256"] for r in cases}) == 60, "Case count")
    check(len(labels) == len({r["snippet"] for r in labels}) == 108, "Review count")
    reviewed = defaultdict(lambda: defaultdict(set))
    for r in labels:
        if r["assessment"] != "unclear":
            reviewed[r["case"]][r["section"]].add(r["assessment"])
    results = Counter()
    locs = defaultdict(Counter)
    by_band = defaultdict(Counter)
    by_family = defaultdict(Counter)
    in_sample = set()
    for r in cases:
        cap, out = int(r["maximum"]), int(r["reply_chars"])
        over = out > cap
        band = "above" if over else "below" if out < 7500 else "in_range"
        roll = by_band[band]
        roll["n"] += 1
        same = r["reply_sha256"] == r["memory_sha256"]
        if same:
            a = datetime.fromisoformat(r["logged_utc"]).replace(tzinfo=timezone.utc)
            b = public_time(r["saved_utc"])
            check(
                0 <= (b - a).total_seconds() <= 60 and out == int(r["memory_chars"]),
                "Memory match",
            )
        roll["exact_saved"] += int(same)
        by_family[r["family"]].update(n=1, above=int(over), exact_saved=int(same))
        q = r["case"]
        if not q:
            continue
        a, b, c = [resolve(reviewed[q][v]) for v in ("input", "inside", "beyond")]
        check(q not in in_sample, "Repeated sample")
        in_sample.add(q)
        if a != r["expected_status"]:
            results["unconfirmed_source"] += 1
            continue
        results["confirmed_source"] += 1
        results["source_" + a] += 1
        if any(x not in (a, "unclear") for x in (b, c)):
            tag = "conflict"
        elif b == a:
            tag = "inside"
        elif c == a:
            tag = "beyond"
        else:
            tag = "not_found"
        results[tag] += 1
        locs[band][tag] += 1
        if tag == "beyond":
            results["beyond_exact_saved"] += int(same)
            check(over and int(r["first_id_position"]) > cap, "Late marker")
    check(
        len(in_sample) == 26
        and len(by_family) == 6
        and all(x["n"] == 10 for x in by_family.values()),
        "Sample design",
    )
    return {
        "screened": len(cases),
        "input_sizes": dict(sizes),
        "villages": dict(villages),
        "selected": len(in_sample),
        "snippets": len(labels),
        "status": dict(results),
        "status_by_length": dict(locs),
        "saved_by_band": dict(by_band),
        "saved_by_family": dict(by_family),
    }


id_pattern = r"(?<![\w!#])(?:(?:MR|merge request)[ \t]*[:#]?[ \t]*!?[ \t]*|!)([1-9][0-9]{0,4})\b|(?<!\w)(?:issues?|bug|ticket)[ \t]*#?[ \t]*([1-9][0-9]{0,4})\b"
rid = re.compile(id_pattern, re.IGNORECASE)
state = re.compile(r"\b(merged|closed|open)\b", re.IGNORECASE)


def key(mt):
    return ("!" if mt[1] else "#") + (mt[1] or mt[2])


def candidates(t):
    f = 0
    for m in re.finditer(r"[\n;|。]|(?<=[.?])\s+(?=[A-Z#])|\Z", t):
        seg = t[f : m.start()]
        ids = list(rid.finditer(seg))
        terms = list(state.finditer(seg))
        start = f
        f = m.end()
        if len(ids) != 1 or len(terms) != 1:
            continue
        a = ids[0]
        b = terms[0]
        gap = max(a.start() - b.end(), b.start() - a.end(), 0)
        lo, hi = min(a.start(), b.start()), max(a.end(), b.end())
        if gap > 48:
            continue
        if re.search(
            r"\b(?:not|never|unless|if|before|once|after|when|might|whether|will|could|should|would|to be|wasn.t|hasn.t|weren.t|until)\b|\?",
            seg[max(0, lo - 20) : hi + 6],
            re.IGNORECASE,
        ):
            continue
        yield key(a), b[1].lower(), start + lo, start + hi


def group(t):
    c = {}
    for k, b, l, h in candidates(t):
        c.setdefault(k, set()).add(b)
    return {k: next(iter(v)) for k, v in c.items() if len(v) == 1}


allowed = {
    "before",
    "after",
    "sent",
    "send",
    "keep",
    "active",
    "confirmed",
    "yet",
    "reopened",
    "unmerged",
    "was",
    "had",
    "has",
    "is",
    "are",
    "been",
    "latest",
    "still",
    "merge",
    "merged",
    "closed",
    "open",
    "pending",
    "blocked",
    "mr",
    "request",
    "issue",
    "fix",
    "new",
    "old",
    "replied",
    "discussion",
    "already",
    "now",
    "then",
    "resolved",
    "approved",
    "all",
    "may",
    "except",
    "leave",
    "needs",
    "waiting",
    "by",
    "and",
    "did",
    "not",
    "never",
    "file",
    "state",
    "submitted",
    "done",
    "until",
    "no",
    "yes",
    "review",
    "status",
    "since",
    "this",
    "failed",
    "with",
    "without",
    "unable",
    "currently",
    "just",
    "found",
    "reject",
    "rejected",
    "action",
    "follow",
    "up",
    "close",
    "as",
    "at",
    "tagged",
    "mostly",
    "in",
    "draft",
    "out",
    "said",
    "but",
    "became",
    "were",
    "remain",
    "awaiting",
    "reply",
    "start",
    "visible",
    "only",
}


def mask(s):
    s = re.sub(
        r"[a-zA-Z0-9_\-]+",
        lambda m: m[0].lower() if m[0].lower() in allowed else "_",
        s,
    )
    s = re.sub(r"[^a-z ,_!:;?().#→✓✅]+", " ", s)
    return re.sub(r"[_ ]+", "_", s).replace("_", " … ").strip()


def extracts(text, tok):

    for mt in re.finditer(r"(?<![0-9a-zA-Z_])" + tok[1:] + r"\b", text):
        start = mt.start()
        end = mt.end()
        if (
            "#"
            if text[max(start - 1, 0) : start] == "#"
            else "!"
            if text[max(start - 1, 0) : start] == "!"
            else ""
        ) != tok[0]:
            a = next(
                (
                    m
                    for m in rid.finditer(text[max(0, start - 22) : end])
                    if key(m) == tok
                ),
                None,
            )
            if not a:
                continue
        ll = max(0, start - 97, text.rfind("\n", 0, start) + 1)
        rr = min(end + 100, (text.find("\n", end) + 1 or len(text)))
        l, r = text[ll:start], text[end:rr]
        if not state.search(l + r):
            continue
        yield ll, rr, mask(l) + " TARGET " + mask(r)


def spot_control(rows):
    """Inspect a local copy of the fixed daily archives by record hash."""
    import io
    import json

    import parsing
    import zstandard
    from check_archive import locate

    targets = {x["row_sha256"]: x for x in table("saved_versions.csv")}
    random_rows = {x["row_sha256"]: x for x in table("length_sample.csv")}
    selected = set(targets) | set(random_rows)
    result = []
    for part in table("shards.csv"):
        name = rows / part["path"]
        with (
            name.open("rb") as f,
            zstandard.ZstdDecompressor().stream_reader(f) as z,
            io.BufferedReader(z, 1 << 20) as stream,
        ):
            for line in stream:
                fingerprint = hashlib.sha256(line.rstrip(b"\r\n")).hexdigest()
                if fingerprint not in selected:
                    continue
                selected.remove(fingerprint)
                c = json.loads(line)
                x = targets.get(fingerprint) or random_rows[fingerprint]
                inst, prior, _ = locate(c["input"])
                body = parsing.WRAPPER.sub("", prior).strip()
                text = parsing.output_fields(c["output"], False)[0]
                _, _, cap = parsing.instruction_shape(inst)
                check(
                    len(text) == int(x["reply_chars"])
                    and cap == int(x["maximum"])
                    and c["created_at"] == x["logged_utc"],
                    "Reply metadata",
                )
                if fingerprint in random_rows:
                    check(
                        parsing.utf16(text) == int(x["reply_utf16"]), "UTF-16 lengths"
                    )
                    continue
                check(
                    hashlib.sha256(text.encode()).hexdigest() == x["reply_sha256"],
                    "Raw reply digest",
                )
                status = group(body)
                check(bool(status) == bool(x["case"]), "Screen selection")
                if not status:
                    continue
                uid = c["id"]
                item = min(
                    status,
                    key=lambda k: hashlib.sha256(
                        ("42/" + uid + "/" + k).encode()
                    ).digest(),
                )
                check(x["expected_status"] == status[item], "Source status")
                first = next(
                    (m.start() + 1 for m in rid.finditer(text) if key(m) == item), ""
                )
                check(str(first) == x["first_id_position"], "Identifier offset")
                result.append((uid, item, x, body, text))
    check(not selected, "Missing source records")
    markers = []
    for i, (_, item, x, body, text) in enumerate(sorted(result), 1):
        cap = int(x["maximum"])
        check(int(x["case"]) == i, "Sample order")
        for name, fragment in [
            ("input", body),
            ("inside", text[:cap]),
            ("beyond", text[cap:]),
        ]:
            for start, end, masked in extracts(fragment, item):
                markers.append(
                    (i, name, start, end, hashlib.sha256(masked.encode()).hexdigest())
                )
    random.Random(77).shuffle(markers)
    for marker, entry in zip(markers, table("masked_labels.csv"), strict=True):
        check(
            tuple(map(str, marker))
            == tuple(
                entry[k] for k in ("case", "section", "start", "end", "masked_sha256")
            ),
            "Masked cue",
        )
    print("Source selection and cue hashes match.")


def paired_snapshot():
    """Time and two length counts are weaker evidence than a hash match."""
    strata = defaultdict(Counter)
    sample = table("length_sample.csv")
    check(len(sample) == len({x["row_sha256"] for x in sample}) == 120, "Length sample")
    check(
        not {x["row_sha256"] for x in sample}
        & {x["row_sha256"] for x in table("saved_versions.csv")},
        "Overlap between persistence samples",
    )
    for x in sample:
        a = datetime.fromisoformat(x["logged_utc"]).replace(tzinfo=timezone.utc)
        n = int(x["reply_chars"])
        cap = int(x["maximum"])
        check(n > cap and (2 * n > 3 * cap) == (x["band"] == "over_50"), "Excess band")
        same = False
        if x["saved_utc"]:
            b = public_time(x["saved_utc"])
            check(0 <= (b - a).total_seconds() <= 60, "Timing")
            same = (
                x["reply_chars"] == x["memory_chars"]
                and x["reply_utf16"] == x["memory_utf16"]
            )
        strata[x["family"] + " " + x["band"]].update(n=1, matched=int(same))
    check(
        len(strata) == 12 and all(v["n"] == 10 for v in strata.values()),
        "Stratification",
    )
    return {
        "n": len(sample),
        "both_lengths": sum(x["matched"] for x in strata.values()),
        "strata": dict(strata),
    }


def followup():
    cases = table("saved_versions.csv")
    rows = table("followup.csv")
    prior = {r["case"]: r for r in cases if r["case"]}
    check(len(rows) == len({r["case"] for r in rows}) == 5, "Follow-up count")
    intervals = []
    counts = Counter()
    for r in rows:
        old = prior[r["case"]]
        check(
            r["saved_utc"] == old["saved_utc"]
            and old["reply_sha256"] == old["memory_sha256"],
            "Mismatched memory",
        )
        saved = public_time(r["saved_utc"])
        start = public_time(r["first_session_utc"])
        end = public_time(r["next_memory_utc"])
        check(saved < start < end, "Time ordering")
        check(
            int(old["first_id_position"]) > int(old["maximum"]), "Identifier in prefix"
        )
        check(
            1
            <= int(r["first_evidence_start"])
            <= int(r["first_evidence_end"])
            <= int(r["next_chars"]),
            "Evidence offsets",
        )
        counts["still_present"] += int(r["next_status"] == old["expected_status"])
        intervals.append((end - saved).total_seconds())
        for k in ("turns_in_window", "messages_with_id", "actions_with_id"):
            counts[k] += int(r[k])
    return {
        "tracked": len(rows),
        "min_seconds": min(intervals),
        "max_seconds": max(intervals),
        **counts,
    }


if __name__ == "__main__":
    import argparse
    import json

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--root", type=Path, help="Optional local copy of the authorized daily files"
    )
    args = cli.parse_args()
    print(
        json.dumps(
            {
                "replay": analyze(),
                "time_length_sample": paired_snapshot(),
                "followup": followup(),
            },
            indent=2,
            sort_keys=True,
        )
    )
    if args.root:
        spot_control(args.root)
