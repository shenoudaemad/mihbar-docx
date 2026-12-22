"""A practical subset of the Unicode Bidirectional Algorithm (UAX #9).

Implements P2-P3, the explicit-embedding stack (X1-X9) for LRE/RLE/LRO/RLO/PDF
and isolates, W1-W7, N1-N2, I1-I2, L1 and L2.  N0 (bracket pairs) is not
implemented; brackets are resolved as ordinary neutrals and mirrored in RTL
runs.  This is enough for Arabic/English/digit mixed text, which is what the
engine targets, and the gap is listed in the README.
"""
import re
from unicodedata import bidirectional as _bc

NUMBER_CLUSTER_RE = re.compile(
    r"(?<![\w])(?:[0-9\u0660-\u0669]+(?:[.,:/\-\u2013\u2014][0-9\u0660-\u0669]+)+)(?![\w])")

STRONG = {"L", "R", "AL"}
ISOLATE_INIT = {"LRI", "RLI", "FSI"}
ISOLATE_FMT = {"LRI", "RLI", "FSI", "PDI"}
REMOVED = {"LRE", "RLE", "LRO", "RLO", "PDF", "BN", "LRI", "RLI", "FSI", "PDI"}
NEUTRAL = {"B", "S", "WS", "ON", "LRI", "RLI", "FSI", "PDI"}
NUMBER = {"EN", "AN"}

MIRROR = {
    "(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{",
    "<": ">", ">": "<", "«": "»", "»": "«", "‹": "›", "›": "‹",
    "‫": "‫",
}


def bidi_class(ch):
    return _bc(ch) or "L"


def base_level(types, rtl_hint=False):
    """P2/P3: first strong character decides; rtl_hint breaks ties."""
    for t in types:
        if t == "L":
            return 0
        if t in ("R", "AL"):
            return 1
    return 1 if rtl_hint else 0


def resolve_levels(text, rtl_hint=False):
    """Return (levels, base) for a single paragraph / line of text."""
    types = [bidi_class(ch) for ch in text]
    n = len(types)
    if n == 0:
        return [], (1 if rtl_hint else 0)
    base = base_level(types, rtl_hint)
    levels = [base] * n
    # --- X1-X9: explicit embeddings and overrides -------------------------
    stack = [(base, None, False)]        # (level, override, isolate)
    overflow = 0
    for i, t in enumerate(types):
        level, override, _iso = stack[-1]
        if t in ("RLE", "LRE", "RLO", "LRO"):
            levels[i] = level
            if override is not None:
                types[i] = override
            new = level + (1 if (level % 2 == 0) == (t in ("RLE", "RLO")) else 2)
            # RLE: least greater odd; LRE: least greater even
            if t in ("RLE", "RLO"):
                new = level + 1 if level % 2 == 0 else level + 2
            else:
                new = level + 2 if level % 2 == 0 else level + 1
            if new <= 125 and overflow == 0:
                stack.append((new, {"RLO": "R", "LRO": "L"}.get(t), False))
            else:
                overflow += 1
            continue
        if t == "PDF":
            levels[i] = level
            if overflow:
                overflow -= 1
            elif len(stack) > 1:
                stack.pop()
            continue
        if t in ISOLATE_INIT:
            levels[i] = level
            if override is not None:
                types[i] = override
            if t == "RLI":
                new = level + 1 if level % 2 == 0 else level + 2
            elif t == "LRI":
                new = level + 2 if level % 2 == 0 else level + 1
            else:  # FSI: look at the enclosed text
                j = i + 1
                depth = 0
                found = None
                while j < n:
                    tj = types[j]
                    if tj in ISOLATE_INIT:
                        depth += 1
                    elif tj == "PDI":
                        if depth == 0:
                            break
                        depth -= 1
                    elif depth == 0 and tj in STRONG:
                        found = tj
                        break
                    j += 1
                new = (level + 1 if level % 2 == 0 else level + 2) if found in ("R", "AL") \
                    else (level + 2 if level % 2 == 0 else level + 1)
            if new <= 125 and overflow == 0:
                stack.append((new, None, True))
            else:
                overflow += 1
            continue
        if t == "PDI":
            levels[i] = level
            if overflow:
                overflow -= 1
            else:
                while len(stack) > 1:
                    lv, _o, iso = stack.pop()
                    if iso:
                        break
            continue
        levels[i] = stack[-1][0]
        if override is not None:
            types[i] = override
    # --- W1-W7 ------------------------------------------------------------
    for i in range(n):
        if types[i] == "NSM":
            prev = None
            for j in range(i - 1, -1, -1):
                if types[j] not in REMOVED:
                    prev = types[j]
                    break
            if prev in ("L", "R", "AL", "EN", "AN"):
                types[i] = prev
            else:
                types[i] = "ON"
    # W2: EN -> AN when the last strong type is AL
    last_strong = None
    for i in range(n):
        if types[i] in ("L", "R", "AL"):
            last_strong = types[i]
        elif types[i] == "EN" and last_strong == "AL":
            types[i] = "AN"
    # W3: AL -> R
    for i in range(n):
        if types[i] == "AL":
            types[i] = "R"
    # W4: single separator between numbers
    for i in range(1, n - 1):
        if types[i] in ("ES", "CS"):
            a, b = types[i - 1], types[i + 1]
            if a == "EN" and b == "EN":
                types[i] = "EN"
            elif types[i] == "CS" and a == "AN" and b == "AN":
                types[i] = "AN"
    # W5: ET adjacent to EN
    i = 0
    while i < n:
        if types[i] == "ET":
            j = i
            while j < n and types[j] == "ET":
                j += 1
            before = types[i - 1] if i > 0 else None
            after = types[j] if j < n else None
            if before == "EN" or after == "EN":
                for k in range(i, j):
                    types[k] = "EN"
            i = j
        else:
            i += 1
    # W6: remaining separators/terminators -> ON
    for i in range(n):
        if types[i] in ("ET", "ES", "CS"):
            types[i] = "ON"
    # W7: EN -> L when last strong is L
    last_strong = None
    for i in range(n):
        if types[i] in ("L", "R"):
            last_strong = types[i]
        elif types[i] == "EN" and last_strong == "L":
            types[i] = "L"
    # --- N1-N2 -----------------------------------------------------------
    def strong_of(t):
        if t in ("L", "R"):
            return t
        if t in ("EN", "AN"):
            return "R"
        return None

    i = 0
    while i < n:
        if types[i] in NEUTRAL or types[i] in ("ES", "CS", "ET"):
            j = i
            while j < n and (types[j] in NEUTRAL or types[j] in ("ES", "CS", "ET")):
                j += 1
            before = None
            for k in range(i - 1, -1, -1):
                s = strong_of(types[k])
                if s:
                    before = s
                    break
            after = None
            for k in range(j, n):
                s = strong_of(types[k])
                if s:
                    after = s
                    break
            e = levels[i - 1] if i > 0 else base
            resolved = before if (before is not None and before == after) else \
                ("R" if e % 2 else "L")
            for k in range(i, j):
                types[k] = resolved
            i = j
        else:
            i += 1
    # --- I1-I2 -----------------------------------------------------------
    for i in range(n):
        t = types[i]
        if levels[i] % 2 == 0:
            if t == "R":
                levels[i] += 1
            elif t in ("AN", "EN"):
                levels[i] += 2
        else:
            if t in ("L", "EN", "AN"):
                levels[i] += 1
    # --- dates, times, decimals: one LTR unit -----------------------------
    isolate_numbers(text, levels, base)
    # --- L1 --------------------------------------------------------------
    trailing = True
    for i in range(n - 1, -1, -1):
        t = types[i]
        if t in ("WS", "S", "B") or bidi_class(text[i]) in ("WS", "S", "B", "BN"):
            if trailing or bidi_class(text[i]) in ("S", "B"):
                levels[i] = base
        elif t in ISOLATE_FMT:
            levels[i] = base
        else:
            trailing = False
    return levels, base


def isolate_numbers(text, levels, base):
    """Keep dates, times, decimals and versions in a single LTR unit.

    Plain UAX#9 leaves the "-" of 2026-12-22 at the paragraph level, which
    reverses the parts.  Word and LibreOffice keep such runs together, so the
    whole cluster is raised to one even level.
    """
    for m in NUMBER_CLUSTER_RE.finditer(text):
        lvl = base if base % 2 == 0 else base + 1
        for i in range(m.start(), m.end()):
            levels[i] = lvl


def runs(levels):
    """Maximal same-level runs, logical order: [(start, end, level)]."""
    out = []
    for i, lv in enumerate(levels):
        if out and out[-1][2] == lv:
            out[-1] = (out[-1][0], i + 1, lv)
        else:
            out.append((i, i + 1, lv))
    return out


def visual_order(runs_list):
    """L2 applied at run granularity: returns runs in visual (drawing) order."""
    order = list(runs_list)
    if not order:
        return order
    max_level = max(r[2] for r in order)
    min_odd = min([r[2] for r in order if r[2] % 2] or [max_level + 1])
    for lvl in range(max_level, min_odd - 1, -1):
        i = 0
        while i < len(order):
            if order[i][2] >= lvl:
                j = i
                while j < len(order) and order[j][2] >= lvl:
                    j += 1
                order[i:j] = list(reversed(order[i:j]))
                i = j
            else:
                i += 1
    return order


def mirror_char(ch):
    return MIRROR.get(ch, ch)
