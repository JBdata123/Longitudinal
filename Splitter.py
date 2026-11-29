"""
Core logic: raw match XML -> 1st half XML + 2nd half XML.

Rules were reverse-engineered from the example OpenField_1st_half / 2nd_half files:
  * Only <instance> elements are passed through, with just ID / start / end / code
    (labels, free_text, SORT_INFO, ROWS are dropped).
  * Player instances ("18. Emilia Pelgander") are dropped.
  * Only whitelisted codes are kept (Post-match, Coach Review, Half Time Organiser, ... are dropped).
  * A few codes are renamed (Kick-off -> Start, "/" removed from some names).
  * Times are NOT rebased: both halves keep the original video timeline.
  * Split rule: 1st half = instances starting BEFORE the 2nd-half kick-off,
                2nd half = instances starting AT/AFTER it. IDs restart at 1 in each file.
  * Output is a single-line <file><ALL_INSTANCES>...</ALL_INSTANCES></file> UTF-8 document.
"""
from __future__ import annotations

import codecs
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- defaults

PLAYER_RE = re.compile(r"^\s*\d+\s*\.\s+\S")  # "18. Emilia Pelgander"

KICKOFF_CODES = {"Kick-off", "Start"}

DEFAULT_RENAMES = {
    "Kick-off": "Start",
    "LCFC Shot Off/Blocked": "LCFC Shot Off and Blocked",
    "Opp Shot Off/Blocked": "Opp Shot Off and Blocked",
    "LCFC Wide/Deep Cross": "LCFC Wide and Deep Cross",
    "Opp Wide/Deep Cross": "Opp Wide and Deep Cross",
}


def _default_whitelist() -> list[str]:
    neutral = [
        "Start",
        "Ball Out",
        "Contested Possession",
        "Offside",
        "In Possession HT (Analyst)",
        "Out of Possession HT (Analyst)",
        "In Possession HT (Bench)",
        "Out of Possession HT (Bench)",
        "Set Piece HT (Analyst)",
        "Set Piece HT (Bench)",
    ]
    per_side = [
        "Possession", "Throw-in", "Goal-kick", "Free-kick", "Corner",
        "Shot", "Shot Off and Blocked", "Shot On Target", "Goal",
        "Big Chance", "Penalty", "Penalty Won", "Transition Shot", "High Press Shot",
        "Cut Back", "Cut Back Successful", "Cut Back Unsuccessful",
        "Final Third Entry", "Final Third Entry Left",
        "Final Third Entry Central", "Final Third Entry Right",
        "Penalty Box Entry Successful", "Penalty Box Entry Unsuccessful",
        "In Behind Pass", "In Behind Pass Successful", "In Behind Pass Unsuccessful",
        "Pocket Pass", "Pocket Pass Successful", "Pocket Pass Unsuccessful",
        "Wide/Deep Cross Successful", "Wide/Deep Cross Unsuccessful",
    ]
    # Seen in the example outputs for Opp only (the LCFC parents are absent there)
    opp_only = ["Penalty Box Entry", "Wide and Deep Cross"]
    out = list(neutral)
    for side in ("LCFC", "Opp"):
        out += [f"{side} {c}" for c in per_side]
    out += [f"Opp {c}" for c in opp_only]
    return out


DEFAULT_WHITELIST = _default_whitelist()


# --------------------------------------------------------------------------- data

@dataclass
class Inst:
    start_txt: str
    end_txt: str
    start: float
    end: float
    code: str


@dataclass
class SplitInfo:
    split_time: float
    method: str                      # "gap", "kickoff-fallback", "manual"
    confidence: str                  # "high" / "low"
    note: str
    kickoffs: list[float] = field(default_factory=list)
    gap: tuple[float, float] | None = None


@dataclass
class Result:
    first: list[Inst]
    second: list[Inst]
    split: SplitInfo
    total_in: int
    skipped_malformed: int
    dropped_players: int
    dropped_codes: Counter
    renamed: Counter
    unknown_new_codes: Counter       # dropped codes that look like normal match codes (worth reviewing)


# --------------------------------------------------------------------------- parsing

def _decode(data: bytes) -> str:
    for bom, enc in ((codecs.BOM_UTF8, "utf-8-sig"),
                     (codecs.BOM_UTF16_LE, "utf-16"),
                     (codecs.BOM_UTF16_BE, "utf-16")):
        if data.startswith(bom):
            return data.decode(enc)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def parse_raw(data: bytes) -> tuple[list[Inst], int]:
    """Return (instances, number_of_malformed_instances_skipped)."""
    text = _decode(data)
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text)  # encoding declaration may lie after decoding
    root = ET.fromstring(text)
    out, bad = [], 0
    for el in root.iter("instance"):
        s, e, c = el.findtext("start"), el.findtext("end"), el.findtext("code")
        try:
            out.append(Inst(s.strip(), e.strip(), float(s), float(e), c.strip()))
        except (AttributeError, ValueError):
            bad += 1
    return out, bad


# --------------------------------------------------------------------------- half-time detection

def _is_flow(code: str) -> bool:
    if code in ("Ball Out", "Contested Possession"):
        return True
    return code.endswith(" Possession") and "HT" not in code and "Post-match" not in code


def detect_split(insts: list[Inst], min_gap: float = 40.0) -> SplitInfo:
    """
    Half-time = the biggest hole in the possession / ball-out chain in the middle of the match,
    split at the kick-off that follows it. This is deliberately NOT 'the 2nd Kick-off', because
    a goal in the 1st half creates an extra kick-off and would shift the split.
    """
    kos = sorted(i.start for i in insts if i.code in KICKOFF_CODES)
    flow = sorted((i for i in insts if _is_flow(i.code)), key=lambda i: i.start)
    if not flow:
        raise ValueError("No possession / ball-out instances found, so half-time cannot be detected.")

    lo, hi = flow[0].start, max(i.end for i in flow)
    span = hi - lo
    gaps, running_end = [], flow[0].end
    for i in flow[1:]:
        if i.start - running_end > 0:
            gaps.append((running_end, i.start))
        running_end = max(running_end, i.end)
    middle = [g for g in gaps if lo + 0.25 * span <= (g[0] + g[1]) / 2 <= lo + 0.75 * span]
    best = max(middle, key=lambda g: g[1] - g[0], default=None)

    if best and best[1] - best[0] >= min_gap:
        ko = next((k for k in kos if best[0] <= k <= best[1] + 5), None)
        if ko is not None:
            return SplitInfo(ko, "gap", "high",
                             f"Half-time gap of {best[1]-best[0]:.0f}s found; split at the kick-off after it.",
                             kos, best)
        return SplitInfo(best[1], "gap", "low",
                         "Half-time gap found but no kick-off sits right after it; split at the first "
                         "possession after the gap.", kos, best)

    if len(kos) >= 2:
        return SplitInfo(kos[1], "kickoff-fallback", "low",
                         "No clear half-time gap found; used the 2nd kick-off. If there was a goal in the "
                         "1st half this will be wrong - pick the correct kick-off manually.", kos, None)
    raise ValueError("Could not find half-time (no gap and fewer than 2 kick-offs). Enter a split time manually.")


# --------------------------------------------------------------------------- processing

def process(raw: bytes,
            whitelist: list[str] | None = None,
            renames: dict[str, str] | None = None,
            split_override: float | None = None,
            min_gap: float = 40.0) -> Result:
    whitelist = DEFAULT_WHITELIST if whitelist is None else whitelist
    renames = DEFAULT_RENAMES if renames is None else renames
    allowed = set(whitelist)

    insts, bad = parse_raw(raw)
    kept, dropped, renamed = [], Counter(), Counter()
    players = 0
    for i in insts:
        if PLAYER_RE.match(i.code):
            players += 1
            continue
        new = renames.get(i.code, i.code)
        if new != i.code:
            renamed[f"{i.code} -> {new}"] += 1
        if new not in allowed:
            dropped[i.code] += 1
            continue
        kept.append(Inst(i.start_txt, i.end_txt, i.start, i.end, new))

    # detect on the *original* instances (needs possession/kick-off even if not kept)
    if split_override is None:
        info = detect_split(insts, min_gap)
    else:
        info = SplitInfo(split_override, "manual", "high", "Manual split time.",
                         sorted(i.start for i in insts if i.code in KICKOFF_CODES))

    kept.sort(key=lambda i: i.start)  # stable: keeps raw order for ties
    first = [i for i in kept if i.start < info.split_time]
    second = [i for i in kept if i.start >= info.split_time]

    looks_normal = re.compile(r"^(LCFC|Opp) ")
    unknown = Counter({c: n for c, n in dropped.items() if looks_normal.match(c)})
    return Result(first, second, info, len(insts), bad, players, dropped, renamed, unknown)


def build_xml(insts: list[Inst]) -> bytes:
    root = ET.Element("file")
    allx = ET.SubElement(root, "ALL_INSTANCES")
    for n, i in enumerate(insts, 1):
        el = ET.SubElement(allx, "instance")
        for tag, val in (("ID", str(n)), ("start", i.start_txt), ("end", i.end_txt), ("code", i.code)):
            ET.SubElement(el, tag).text = val
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def fmt_time(sec: float) -> str:
    sec = int(round(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
