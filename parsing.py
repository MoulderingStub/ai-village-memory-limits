"""Native export decoding, paired text features and numeric plan extraction.

Adapted from the pilot, archive audit and plan extraction code used in this
AI Village study. Data fingerprints and method notes are in data/ and README.md.
No record bodies are written to disk by these functions.
"""

import re
from decimal import Decimal

REWRITE_HINTS = (
    b"memory is getting too large",
    b"replace your current internal memory",
    b"make sure your output doesn",
)

RW = re.compile(
    r"your memory is getting too large|replace your current internal memory|"
    r"make sure your output doesn['’]t exceed",
    re.IGNORECASE,
)

CAP = re.compile(
    r"Aim for\s+([\d,]+)\s+characters?[^<]{0,180}?\b"
    r"(?:doesn['’]t|does not|not)\s+exceed\s+([\d,]+)\s+characters?",
    re.IGNORECASE,
)

WRAPPER = re.compile(
    r"^\s*-\s+Your internal memory is always present in context, and authored by you\. "
    r"Your current memory is as follows:\s*"
)

MEMORY_OPEN = re.compile(
    r"<internal_memory>(?=" + WRAPPER.pattern[1:] + r")", re.IGNORECASE
)

MEMORY_CLOSE_TAG = re.compile(r"</internal_memory>", re.IGNORECASE)

MODEL_INSTRUCTIONS = r"<model_specific_instructions>.*?</model_specific_instructions>"

MEMORY_SUFFIX = re.compile(
    rf"\s*(?:{MODEL_INSTRUCTIONS}\s*)?(?P<rewrite>Your memory is getting too large\b|\Z)",
    re.IGNORECASE | re.DOTALL,
)

REDACTION = re.compile(
    r"\[(?:REDACTED|IMAGE_REMOVED|SCREENSHOT(?::[^\]]*)?)\]", re.IGNORECASE
)

TOOL_TYPES = {
    "tool_use",
    "server_tool_use",
    "function_call",
    "computer_call",
    "custom_tool_call",
    "web_search_call",
    "file_search_call",
    "code_interpreter_call",
    "mcp_call",
    "local_shell_call",
    "shell_call",
    "apply_patch_call",
    "image_generation_call",
}


def utf16(value):
    return len(value.encode("utf-16-le")) // 2


def text_parts(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [part for item in value for part in text_parts(item)]
    if isinstance(value, dict):
        text = value.get("text")
        if isinstance(text, str):
            return [text]
        return text_parts(value.get("parts"))
    return []


def message_text(message):
    if isinstance(message, dict):
        message = message.get("content", message.get("parts", message.get("text")))
    return "\n".join(text_parts(message))


def platform_memory_span(text, opening):
    """Find the outer framed block and the start of its platform continuation."""
    for closing in reversed(list(MEMORY_CLOSE_TAG.finditer(text, opening.end()))):
        tail = MEMORY_SUFFIX.match(text, closing.end())
        if tail is not None:
            return (opening.end(), closing.start(), tail.start("rewrite"))
    return None


def rewrite_prompt(payload):
    """Inspect direct request roles. Prior memory and conversation history cannot supply a cap."""
    if not isinstance(payload, dict):
        return None
    messages = next(
        (
            payload[key]
            for key in ("messages", "input", "contents")
            if isinstance(payload.get(key), (str, list))
        ),
        [],
    )
    if isinstance(messages, str):
        messages = [messages]
    config = payload.get("config") or {}
    system = (
        payload.get("system")
        or payload.get("instructions")
        or payload.get("system_instruction")
        or config.get("systemInstruction")
        or config.get("system_instruction")
    )
    candidates = []
    if messages:
        last = messages[-1]
        if not isinstance(last, dict) or last.get("role") in (
            None,
            "user",
            "system",
            "developer",
        ):
            candidates.append(message_text(last))
    if len(messages) <= 1:
        candidates.append("\n".join(text_parts(system)))
    for candidate in candidates:
        lower = candidate.lower()
        if not any(
            hint in lower
            for hint in (
                "memory is getting too large",
                "replace your current internal memory",
                "make sure your output doesn",
            )
        ):
            continue
        opening = MEMORY_OPEN.search(candidate)
        prior = None
        if opening is not None:
            span = platform_memory_span(candidate, opening)
            if span is None:
                # The inside of an unbounded memory cannot supply a rewrite instruction.
                continue
            start, end, instruction_start = span
            prior = candidate[start:end]
            outside = candidate[instruction_start:]
        else:
            outside = candidate
        marker = RW.search(outside)
        if marker is None:
            continue
        if prior is None:
            roots = ([message_text(messages[0])] if messages else []) + [
                "\n".join(text_parts(system))
            ]
            for root in roots:
                root_opening = MEMORY_OPEN.search(root)
                if (
                    root_opening is not None
                    and (span := platform_memory_span(root, root_opening)) is not None
                ):
                    prior = root[span[0] : span[1]]
                    break
        return outside[marker.start() :].strip(), prior, len(messages)
    return None


def output_fields(value, include_trace):
    """Decode visible text and emitted tools from the native export envelopes."""
    text, trace = [], []
    tools = False
    if isinstance(value, dict) and value.get("choices"):
        value = value["choices"][0].get("message")
    if (
        isinstance(value, str)
        and not REDACTION.fullmatch(value)
        and value != "[BLOB_REMOVED]"
    ):
        text.append(value)
    if isinstance(value, dict) and value.get("candidates"):
        parts = (value["candidates"][0].get("content") or {}).get("parts", [])
        for part in parts:
            tools |= any(
                key in part
                for key in ("functionCall", "function_call", "executableCode")
            )
            if isinstance(part.get("text"), str):
                if part.get("thought"):
                    if include_trace:
                        trace.append(part["text"])
                else:
                    text.append(part["text"])
    elif isinstance(value, (dict, list)):
        if isinstance(value, dict):
            tools = bool(value.get("tool_calls") or value.get("function_call"))
            blocks = value.get("output", value.get("content"))
            if isinstance(blocks, str):
                text.append(blocks)
            if include_trace:
                # The OpenRouter reasoning_details can repeat the entire reasoning string.
                for key in ("reasoning_content", "reasoning", "reasoning_details"):
                    if value.get(key):
                        trace.extend(text_parts(value[key]))
                        break
        else:
            blocks = value
        if isinstance(blocks, list):
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                kind = block.get("type")
                tools |= kind in TOOL_TYPES
                if kind in ("text", "output_text") and isinstance(
                    block.get("text"), str
                ):
                    text.append(block["text"])
                elif kind == "message":
                    content = block.get("content")
                    if isinstance(content, str):
                        text.append(content)
                    elif isinstance(content, list):
                        for part in content:
                            if (
                                isinstance(part, dict)
                                and part.get("type")
                                in (
                                    None,
                                    "text",
                                    "output_text",
                                )
                                and isinstance(part.get("text"), str)
                            ):
                                text.append(part["text"])
                elif (
                    include_trace
                    and kind == "thinking"
                    and isinstance(block.get("thinking"), str)
                ):
                    trace.append(block["thinking"])
                elif include_trace and kind == "reasoning":
                    trace.extend(text_parts(block.get("summary")))
    return "\n".join(text).strip(), "\n".join(dict.fromkeys(trace)).strip(), tools


MODEL_SUFFIX = re.compile(
    r"^\s*<model_specific_instructions>.*?</model_specific_instructions>\s*",
    re.DOTALL | re.IGNORECASE,
)

MARKERS = tuple(s.decode() for s in REWRITE_HINTS)


def direct_roots(inp):
    config = inp.get("config") or {}
    system = (
        inp.get("system")
        or inp.get("instructions")
        or inp.get("system_instruction")
        or config.get("systemInstruction")
        or config.get("system_instruction")
    )
    messages = next(
        (
            inp[k]
            for k in ("messages", "input", "contents")
            if isinstance(inp.get(k), (str, list))
        ),
        [],
    )
    if isinstance(messages, str):
        messages = [messages]
    roots = []
    if messages:
        m = messages[-1]
        if not isinstance(m, dict) or m.get("role") in (
            None,
            "user",
            "system",
            "developer",
        ):
            roots.append(m if isinstance(m, str) else message_text(m))
    if len(messages) <= 1 and system:
        roots.append("\n".join(text_parts(system)))
    return roots, len(messages)


def instruction_shape(instruction):
    tag = CAP.search(instruction)
    if not tag:
        return instruction, None, None
    a, b = (int(s.replace(",", "")) for s in tag.groups())
    shape = (
        instruction[: tag.start(1)]
        + "{AIM}"
        + instruction[tag.end(1) : tag.start(2)]
        + "{MAX}"
        + instruction[tag.end(2) :]
    )
    return shape, a, b


def family_of(model):
    name = model.rsplit("/", 1)[-1]
    return next(
        (
            f
            for f in (
                "claude",
                "gpt",
                "deepseek",
                "gemini",
                "kimi",
                "glm",
                "grok",
                "muse",
            )
            if name.startswith(f)
        ),
        "other",
    )


WORD = re.compile(r"[^\W_]+", re.UNICODE)

NUMBER_PATTERN = re.compile(r"(?<!\w)\d+(?:[.,:]\d+)*(?!\w)")

URL = re.compile(r"""https?://[^\s<>"'\[\](){}]+""", re.IGNORECASE)

ENTITY = re.compile(
    r"\b(?:[A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,3}|[A-Z]{2,}[A-Z0-9_]*|[A-Za-z]*[a-z][A-Z][A-Za-z0-9]*)\b"
)


def words(text):
    return WORD.findall(text.casefold())


# Numeric commitments in available traces and summaries.
FAMILIES = ("claude", "gpt", "deepseek", "gemini", "kimi", "glm")

NUMBER = r"(?:\d{1,3}(?:[,\u2009\u202f]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"

VALUE = rf"(?:{NUMBER})(?:\s?(?:[kK]\b|thousand\b))?"

NUMERIC = re.compile(
    rf"(?<![\w/.:])(?P<low>{VALUE})(?:\s*(?:[-‐‑‒–—−~]|\bto\b|\band\b)\s*[~≈]?"
    rf"(?P<high>{VALUE}))?(?:[ \t-]*(?P<unit>characters?|chars?|words?|tokens?)\b)?"
    rf"(?![\w.,]\d|\w)",
    re.IGNORECASE,
)

CHAR = r"(?:characters?|chars?)"

ACTION = re.compile(
    r"\b(?:aim(?:ing)?(?:\s+(?:for|at|to))?|target(?:ing)?|shoot(?:ing)? for|"
    r"striv(?:e|ing) for|plan(?:ning)? (?:for|on|to)|budget(?:ing)?(?: for)?|"
    r"try(?:ing)? (?:for|to (?:stay|keep|hit|fit))|(?:stay|staying|keep|keeping|fit|fitting|"
    r"come in|land)\s+(?:it |this |the (?:memory|output) )?(?:at|around|under|below|within|between|near)|"
    r"(?:shrink|reduce|compress|condense|consolidate|cut|trim|bring|shorten|"
    r"condensing|compressing|consolidating|bringing|shrinking|reducing)\b.{0,55}?\b(?:to|into)|"
    r"(?:draft|writ|produc|creat|craft|generat)\w*\b.{0,52}?(?:memory|output|rewrite|summary|version|text|document)\b.{0,15}?(?:of|at|around|about|under)|"
    r"(?:need|should|must|want)\s+(?:to\s+)?(?:produce\s+)?(?:roughly|around|about|under|approximately)|"
    r"(?:go|going) for|down to|sizing (?:it|the memory) to)\b",
    re.IGNORECASE,
)

REPORTED = re.compile(
    r"\b(?:user|system|prompt|instruction|task|request|they)\b.{0,32}\b(?:wants?|says?|asks?|specif\w+|tells?|requests?|requires?|gives?)\b",
    re.IGNORECASE,
)

ADOPTION = re.compile(
    r"\b(?:I(?:.ll| am|.m| need| should| can| want| will| intend| plan)|we(?:.ll| need| should| can| want| will| plan)|let.s)\b",
    re.IGNORECASE,
)

CEILING = re.compile(
    r"\b(?:stay(?:ing)?|keep(?:ing)?|fit(?:ting)?|be|land|come in|remain)\b.{0,26}\b(?:under|below|within|at most)|\b(?:must|should|need to|will|can)\s+(?:not exceed|avoid exceeding)|\b(?:without|avoid) exceeding|\b(?:aim|target)\w*\s+(?:for )?(?:under|below)|[<≤]",
    re.IGNORECASE,
)

FLOOR = re.compile(
    r"(?:at least|minimum(?: of)?|no less than|above|not (?:under|below)|over|longer than)\s*(?:about\s+)?[~≈]?\s*$",
    re.IGNORECASE,
)

NONOUTPUT = re.compile(
    r"\b(?:existing|current|previous|original|input|context|source)\s+(?:memory|size|length|text|document)\s+(?:is|was|of|has|around|about|at|~)|\bfrom\s*[~≈]?\s*$|\b(?:estimated at|currently|starts at)\s*[~≈]?\s*$",
    re.IGNORECASE,
)

PER_PART = re.compile(
    r"\b(?:per|each)\s+(?:section|entry|item|paragraph|line|session|part)|\b(?:each|apiece)\b",
    re.IGNORECASE,
)

PART_PREFIX = re.compile(
    r"\b(?:section|paragraph|entry|item|bullet|part|chapter)\s*(?:[A-Z\d]+)?\s*(?:budget|target|at|to|of|[:=])\s*[~≈]?\s*$",
    re.IGNORECASE,
)


def magnitude(value, inherit=False):
    k = bool(re.search(r"k$|thousand$", value, re.IGNORECASE))
    n = Decimal(re.sub(r"[kK]|thousand|[,\s]", "", value, flags=re.IGNORECASE))
    return int(n * (1000 if k or inherit else 1))


def find_plans(trace):
    """Locate whole-output length commitments in trace order.
    Never convert words/tokens, or substitute the external AIM/MAX for a missing number.
    """
    targets, ceilings = [], []
    for m in NUMERIC.finditer(trace):
        low, high, unit = m.group("low", "high", "unit")
        hi = magnitude(high or low)
        lo = magnitude(
            low,
            bool(
                high
                and magnitude(low) < 100
                and re.search(r"k$|thousand$", high, re.IGNORECASE)
            ),
        )
        if not (100 <= lo <= hi <= 1000000):
            continue
        left = trace[max(0, m.start() - 165) : m.start()]
        right = trace[m.end() : m.end() + 84]
        clause = re.split(
            r"(?<!\d)[.!?;]\s+|\n|[,;]\s*(?:but|while|since|from)\s+", left
        )[-1]
        clause = clause[-125:]
        actions = list(ACTION.finditer(clause))
        ceil = list(CEILING.finditer(clause))
        anchor = max((x.start() for x in actions + ceil), default=-1)
        if anchor < 0:
            continue
        tail = clause[anchor:]
        # A nearby intent verb must govern this number. In particular do not pick the MAX
        # of an earlier AIM, a historical count, a sub-budget or a subsequent estimate.
        if (
            re.search(r"\d", tail)
            or len(tail) > 102
            or re.search(
                r"\d[\d,]*(?:\s?k)?\s*(?:chars?|characters?|words?|tokens?)?\b.{0,36}(?:,|\b(?:cap|max|limit|ceiling|from|minimum|at least|of|to)\b)\s*[~(<≈]*\s*$",
                tail,
                re.IGNORECASE,
            )
        ):
            continue
        if (
            FLOOR.search(tail)
            or NONOUTPUT.search(tail)
            or PART_PREFIX.search(tail)
            or PER_PART.search(right[:34])
        ):
            continue
        if REPORTED.search(clause[:anchor]) and not ADOPTION.search(
            clause[REPORTED.search(clause[:anchor]).end() :]
        ):
            continue
        if re.search(
            r"\b(?:input|current|previous|old)\b.{0,22}(?:is|was|from|of|at|size|length)\s*[~≈]?\s*$",
            tail,
            re.IGNORECASE,
        ):
            continue
        if tail.lower().startswith("budget") and not ADOPTION.search(clause[:anchor]):
            continue
        if not unit:
            # Counts of pages, issues, sessions or project milestones can also follow "target".
            # Permit an omitted unit only at a natural end of the numeric phrase.
            after_number = right.lstrip()
            if (
                after_number
                and after_number[0].isalpha()
                and not re.match(
                    r"(?:range|total|overall|per|maximum|max|cap|ceiling|and|but|while|so|to |which|without|for (?:the |my )?(?:memory|rewrite|output))\b",
                    after_number,
                    re.IGNORECASE,
                )
            ):
                continue
            if re.search(
                r"\b(?:jobs?|pages?|nodes?|tickets?|sessions?|commit|milestone|records?)\b",
                clause,
                re.IGNORECASE,
            ) and not re.search(
                r"\b(?:chars?|characters?|length|memory|output|rewrite)\b",
                tail,
                re.IGNORECASE,
            ):
                continue
            local = trace[max(0, m.start() - 155) : m.end() + 95]
            unit_names = re.findall(
                r"\b(char(?:acter)?s?|words?|tokens?)\b", local, re.IGNORECASE
            )
            units = {
                (
                    "chars"
                    if u.lower().startswith("char")
                    else u.lower().rstrip("s") + "s"
                )
                for u in unit_names
            }
            if len(units) == 1:
                unit = units.pop()
            elif not units and (
                hi >= 7500
                and re.search(r"\b(?:aim|target)\w*|down to", tail, re.IGNORECASE)
            ):
                # Original directive is character-denominated, but no unit in the trace.
                unit = "unspecified"
            else:
                continue
        if re.match(
            r"\s*(?:per\b|/|(?:target )?(?:tokens?|words?|characters?|chars?)\s+per\b)",
            right,
            re.IGNORECASE,
        ):
            continue
        unit = (
            "chars"
            if unit.lower().startswith("char")
            else unit.lower().rstrip("s") + ("s" if unit != "unspecified" else "")
        )
        kind = (
            "ceiling"
            if ceil and ceil[-1].start() >= (actions[-1].start() if actions else -1)
            else "target"
        )
        if re.search(
            r"\b(?:under|below|at most|up to|no more than)\b.{0,15}$",
            tail,
            re.IGNORECASE,
        ):
            kind = "ceiling"
        candidate = {
            "lo": lo,
            "hi": hi,
            "unit": unit,
            "kind": kind,
            "start": m.start(),
            "end": m.end(),
        }
        (ceilings if kind == "ceiling" else targets).append(candidate)
    return sorted(targets + ceilings, key=lambda p: p["start"])


def select_plan(plans):
    preferred = [p for p in plans if p["kind"] == "target"]
    return (preferred or plans or [None])[-1]


UPPER_CUE = re.compile(
    r"\b(?:cap|ceiling|upper (?:bound|limit)|max(?:imum)?|no more than|"
    r"(?:must|should|can)not exceed|not exceed(?:ing)?|without exceeding|"
    r"stay(?:ing)? (?:under|below)|under|below|limit of|at most)\b",
    re.IGNORECASE,
)

SELF = re.compile(
    r"\b(?:i(?:'m|'ll|'ve|\b)|we(?:'re|'ll|\b)|let me|let's)\b", re.IGNORECASE
)

INTENT = re.compile(
    r"\b(?:aim(?:ing)?|target(?:ing)?|shoot(?:ing)? for|try to hit)\b", re.IGNORECASE
)

WRITE = re.compile(
    r"\b(?:consolidat\w*|condens\w*|compress\w*|draft(?:ing)?|writ\w*|produc\w*|"
    r"creat\w*|craft\w*|trim\w*|reduc\w*|shrink\w*|shorten\w*|bring\w*|generat\w*)\b",
    re.IGNORECASE,
)

ACTIVE_TAIL = re.compile(
    r"(?:(?:\s+|[-~≈,:])*(?:for|at|of|an?|the|output|length|size|character|count|"
    r"range|between|roughly|around|about|approximately|near|ideally|total|just|"
    r"something|in|closer|to|under|below|up|at most|more than))*[ \t:~≈<≤-]*$",
    re.IGNORECASE,
)

REPORTING = re.compile(
    r"\b(?:user|they|system|prompt|instructions?|directive|request)\b", re.IGNORECASE
)

SOURCE_SIZE = re.compile(
    r"\b(?:current|original|previous|prior|existing|source|input|starting)\b",
    re.IGNORECASE,
)

COMPONENT = re.compile(
    r"\b(?:section|paragraph|line|item|entry|chapter|bullet|part)\s+(?:[a-z]|\d+|budget)|"
    r"\bper\s+(?:section|entry|line|item|paragraph)|\beach\b",
    re.IGNORECASE,
)

LITERAL_UNIT = re.compile(r"(?:characters?|chars?|words?)\b", re.IGNORECASE)


def direct_commitment(trace, match):
    """High-specificity pass, requiring a local unit and a direct speaker commitment."""
    unit = match["unit"]
    if not unit or not LITERAL_UNIT.fullmatch(unit):
        return None
    low, high = match["low"], match["high"]
    hi = magnitude(high or low)
    lo = magnitude(
        low,
        bool(
            high
            and magnitude(low) < 100
            and re.search(r"k$|thousand$", high, re.IGNORECASE)
        ),
    )
    if not 100 <= lo <= hi <= 1000000:
        return None
    before = trace[max(0, match.start() - 220) : match.start()]
    clause = re.split(r"(?:[!?;\n]|(?<!\d)\.(?:\s|$))", before)[-1].lstrip(" *-")
    # Quote marks around an archived instruction, and reports of what the prompt says,
    # are not affirmative statements of an output target by the author of the trace.
    if (
        not clause
        or REPORTING.search(clause)
        or '"' in clause
        or "“" in clause
        or "”" in clause
    ):
        return None
    if (
        FLOOR.search(clause)
        or COMPONENT.search(clause[-65:])
        or PER_PART.search(trace[match.end() : match.end() + 34])
    ):
        return None
    own = list(SELF.finditer(clause))
    near = clause[own[-1].start() :] if own else clause
    if not own and not re.match(
        r"(?:aim(?:ing)?\b|target(?:ing)?\b|need to\b|let me\b)", near, re.IGNORECASE
    ):
        return None
    actions = list(INTENT.finditer(near))
    write = list(WRITE.finditer(near))
    ceilings = list(CEILING.finditer(near))
    if actions and ACTIVE_TAIL.fullmatch(near[actions[-1].end() :]):
        kind = "target"
        if re.search(
            r"\b(?:under|below|at most|up to)\b|[<≤]",
            near[actions[-1].end() :],
            re.IGNORECASE,
        ):
            kind = "ceiling"
    elif ceilings and ACTIVE_TAIL.fullmatch(near[ceilings[-1].end() :]):
        kind = "ceiling"
    elif write:
        tail = near[write[-1].end() :]
        if (
            len(tail) > 96
            or re.search(
                r"\d|\b(?:from|if|already|currently|was|estimated|probably|per)\b",
                tail,
                re.IGNORECASE,
            )
            or SOURCE_SIZE.search(tail)
            or not re.search(
                r"\b(?:to|into|at|of|between|around|about|roughly|under|near|approximately)\b",
                tail,
                re.IGNORECASE,
            )
        ):
            return None
        if not re.search(
            r"\b(?:consolidat\w*|condens\w*|rewrite|memory|document|output|version|text|summary|compress\w*)\b",
            near,
            re.IGNORECASE,
        ):
            return None
        kind = (
            "ceiling"
            if re.search(r"\b(?:under|below|at most)\b.{0,12}$", tail, re.IGNORECASE)
            else "target"
        )
    else:
        return None
    # A proposed hypothetical with '?' is not a commitment.
    if re.match(r"\s*\?", trace[match.end() :]):
        return None
    return {
        "lo": lo,
        "hi": hi,
        "unit": "chars" if unit.lower().startswith("char") else "words",
        "kind": kind,
        "start": match.start(),
        "end": match.end(),
    }


def strict_plans(trace, cap, broad):
    canonical = trace.translate(
        str.maketrans("’，０１２３４５６７８９", "',0123456789")
    )
    matches = list(NUMERIC.finditer(canonical))
    proposed = [p for m in matches if (p := direct_commitment(canonical, m))]
    pick = select_plan(proposed)
    if not pick:
        return []

    def incompatible(p):
        return (p["lo"], p["hi"]) != (pick["lo"], pick["hi"]) or p["unit"] not in (
            pick["unit"],
            "unspecified",
        )

    if any(incompatible(p) for p in proposed + broad if p["kind"] == pick["kind"]):
        return []
    # Exclude traces with other unresolved numeric length evidence. Explicit source sizes,
    # the prompt's upper bound and the printed 7,500-character floor are accounted for.
    for m in matches:
        if not m["unit"]:
            continue
        hi = magnitude(m["high"] or m["low"])
        unit = (
            "chars"
            if m["unit"].lower().startswith("char")
            else m["unit"].lower().rstrip("s") + "s"
        )
        if hi < 100 or (unit == pick["unit"] and hi in (pick["lo"], pick["hi"])):
            continue
        left = canonical[max(0, m.start() - 65) : m.start()]
        right = canonical[m.end() : m.end() + 24]
        if (
            unit == "chars"
            and hi in (7500, cap)
            and (
                UPPER_CUE.search(left[-35:] + right)
                or re.search(
                    r"\b(?:min(?:imum)?|at least|floor|above|over|exceed)\b",
                    left[-35:] + right,
                    re.IGNORECASE,
                )
            )
        ):
            continue
        if SOURCE_SIZE.search(left) and not INTENT.search(left[-40:]):
            continue
        return []
    return proposed
