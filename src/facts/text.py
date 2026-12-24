"""Text helpers the fact checks share: normalising, sentences and the quantities in a sentence.

Everything here is deterministic. ``quantities`` reads digits ("1,000", "29.5", "27%"), number
words ("three", "twenty-one", "one sixth", "29 and a half"), and vague amounts ("hundreds",
"a few", "dozens") as ranges, each with a unit class (length, time, mass, temperature, speed,
percent or count), so two quantities can be compared in the same unit.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

_QUOTES = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201a": "'",
    "\u201b": "'",
    "\u2032": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u201e": '"',
    "\u2033": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u00a0": " ",
    "\u2009": " ",
    "\u202f": " ",
}


def normalise(text: str) -> str:
    """Casefolded, quotes and dashes made plain, whitespace collapsed: for substring tests."""
    text = unicodedata.normalize("NFKC", text or "")
    for a, b in _QUOTES.items():
        text = text.replace(a, b)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\( ", "(", re.sub(r" ([),.;:!?])", r"\1", text))
    return text.strip().casefold()


def quote_in(quote: str, page: str) -> bool:
    """True when ``quote`` occurs in ``page`` after both are normalised."""
    q = normalise(quote).strip(" .\"'")
    return bool(q) and q in normalise(page)


_ABBREV = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|St|vs|e\.g|i\.e|etc|approx|ca|Fig|No)\.$", re.I)
_SPLIT = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"')\]]))\s+(?=[\"'(\[]?[A-Z0-9{])|\n+")


def sentences(text: str) -> list[str]:
    """Split prose into sentences (a line break also ends one). Keeps each sentence's own text."""
    out: list[str] = []
    for part in _SPLIT.split(text or ""):
        part = part.strip()
        if not part:
            continue
        if out and _ABBREV.search(out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", normalise(text))


# ── quantities ──────────────────────────────────────────────────────────────────────────────

_UNITS: dict[str, tuple[str, float]] = {}


def _unit(cls: str, factor: float, *names: str) -> None:
    for n in names:
        _UNITS[n] = (cls, factor)


# Base units: length in inches, time in days, mass in pounds, speed in mph.
_unit("length", 1.0, "inch", "inches", "in")
_unit("length", 12.0, "foot", "feet", "ft")
_unit("length", 36.0, "yard", "yards")
_unit("length", 63360.0, "mile", "miles", "mi")
_unit("length", 0.0393701, "millimetre", "millimetres", "millimeter", "millimeters", "mm")
_unit("length", 0.393701, "centimetre", "centimetres", "centimeter", "centimeters", "cm")
_unit("length", 39.3701, "metre", "metres", "meter", "meters", "m")
_unit("length", 39370.1, "kilometre", "kilometres", "kilometer", "kilometers", "km")
_unit("time", 1 / 86400, "second", "seconds", "sec", "s")
_unit("time", 1 / 1440, "minute", "minutes", "min")
_unit("time", 1 / 24, "hour", "hours", "hr", "h")
_unit("time", 1.0, "day", "days")
_unit("time", 1.0, "night", "nights")
_unit("time", 7.0, "week", "weeks")
_unit("time", 30.44, "month", "months")
_unit("time", 365.25, "year", "years", "yr", "spring", "springs", "summer", "summers", "winter")
_unit("time", 365.25, "winters", "autumn", "autumns", "fall", "falls")
_unit("mass", 1.0, "pound", "pounds", "lb", "lbs")
_unit("mass", 1 / 16, "ounce", "ounces", "oz")
_unit("mass", 0.00220462, "gram", "grams", "g")
_unit("mass", 2.20462, "kilogram", "kilograms", "kg")
_unit("mass", 2000.0, "ton", "tons")
_unit("temperature", 1.0, "°f", "degrees", "degree", "fahrenheit", "f")
_unit("percent", 1.0, "%", "percent", "per cent")

_SMALL = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_SCALE = {"hundred": 100, "thousand": 1000, "million": 1_000_000, "billion": 1_000_000_000}
_DENOM = {
    "half": 2,
    "halves": 2,
    "third": 3,
    "thirds": 3,
    "fourth": 4,
    "fourths": 4,
    "quarter": 4,
    "quarters": 4,
    "fifth": 5,
    "fifths": 5,
    "sixth": 6,
    "sixths": 6,
    "eighth": 8,
    "eighths": 8,
    "tenth": 10,
    "tenths": 10,
}
# Vague amounts as ranges. "hundreds" is 200 to 999: a clutch of 1,000 or more is "thousands".
_VAGUE = {
    "a few": (2, 5),
    "few": (2, 5),
    "a couple of": (2, 3),
    "a couple": (2, 3),
    "several": (3, 9),
    "dozens of": (24, 99),
    "dozens": (24, 99),
    "a dozen": (12, 12),
    "scores of": (40, 99),
    "hundreds and hundreds of": (200, 999),
    "hundreds and hundreds": (200, 999),
    "hundreds of": (200, 999),
    "hundreds": (200, 999),
    "thousands and thousands of": (2000, 99_999),
    "thousands of": (1000, 999_999),
    "thousands": (1000, 999_999),
    "millions of": (2_000_000, 999_999_999),
    "millions": (2_000_000, 999_999_999),
    "billions of": (2e9, 999e9),
    "billions": (2e9, 999e9),
    "a pair of": (2, 2),
    "twice": (2, 2),
    "a single": (1, 1),
}
_SEASONS = {"spring", "summer", "autumn", "fall", "winter"}
_HEDGE = re.compile(
    r"\b(about|around|nearly|almost|roughly|approximately|close to|some|up to|more than|"
    r"over|less than|under|at least|at most|just over|just under)\s*$"
)


@dataclass(frozen=True)
class Quantity:
    low: float
    high: float
    unit_class: str  # length, time, mass, temperature, speed, percent, count
    text: str
    hedge: str = ""  # the word before it: about, more than, ...
    vague: bool = False
    precise: bool = False  # written with decimals or many significant figures
    of: frozenset[str] = frozenset()  # the stems of the few words after it: what is counted

    def as_range(self, tolerance: float | None = None) -> tuple[float, float]:
        lo, hi = self.low, self.high
        h = self.hedge
        if h in ("more than", "over", "at least", "just over"):
            return lo, math.inf
        if h in ("less than", "under", "at most", "just under", "up to"):
            return 0.0, hi
        if tolerance is None:
            if self.vague:
                tolerance = 0.0
            elif h:
                tolerance = 0.05 if self.precise else 0.3
            else:
                tolerance = 0.02
        return lo * (1 - tolerance), hi * (1 + tolerance)


_NUM_WORD = "|".join(sorted(list(_SMALL) + list(_SCALE), key=len, reverse=True))
_DEN_WORD = "|".join(sorted(_DENOM, key=len, reverse=True))
_VAGUE_RE = "|".join(re.escape(v) for v in sorted(_VAGUE, key=len, reverse=True))
_UNIT_RE = "|".join(re.escape(u) for u in sorted(_UNITS, key=len, reverse=True))
_DIGITS = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"

_TOKEN = re.compile(
    rf"(?P<frac>\b(?:a|one|two|three|four|five)[\s-]+(?:{_DEN_WORD})\b)"
    rf"|(?P<digit>(?<![\w.])(?:{_DIGITS})(?:\s*(?:-|to|–|and)\s*(?:{_DIGITS}))?"
    rf"(?:\s+and\s+a\s+half)?(?:\s*(?:{'|'.join(_SCALE)}))?)"
    rf"|(?P<vague>\b(?:{_VAGUE_RE})\b)"
    rf"|(?P<word>\b(?:{_NUM_WORD})(?:[\s-]+(?:and\s+)?(?:{_NUM_WORD}))*(?:\s+and\s+a\s+half)?"
    rf"(?:\s+(?:million|billion))?\b)"
    rf"|(?P<article>\b(?:a|an)\s+(?=(?:{_UNIT_RE})\b))",
    re.I,
)
_SHORT_UNITS = {"in", "m", "s", "h", "g", "f", "mi", "min", "sec", "hr", "yr", "ft", "oz", "lb"}
_LONG_UNIT_RE = "|".join(
    re.escape(u) for u in sorted(set(_UNITS) - _SHORT_UNITS, key=len, reverse=True)
)
_SHORT_UNIT_RE = "|".join(re.escape(u) for u in sorted(_SHORT_UNITS, key=len, reverse=True))
# A unit right after the number ("3 in.", "29.5 days"), or a long unit name up to two words on
# ("three more weeks", "4.5 billion years").
_AFTER_UNIT = re.compile(
    rf"^(?:\s*(?P<short>{_SHORT_UNIT_RE})(?=[\s.,;:)]|$)(?!\s+(?:a|the|an|her|his|its|my|our)\b)"
    rf"|\s*(?:-\s*)?(?:[a-z]+\s+){{0,2}}?(?P<long>{_LONG_UNIT_RE})(?![a-z]))",
    re.I,
)


def _words_value(text: str) -> float | None:
    total, current = 0.0, 0.0
    seen = False
    for w in re.split(r"[\s-]+", text.lower()):
        if w == "and" or not w:
            continue
        if w in _SMALL:
            current += _SMALL[w]
            seen = True
        elif w in _SCALE:
            current = (current or 1) * _SCALE[w]
            if _SCALE[w] >= 1000:
                total += current
                current = 0
            seen = True
        else:
            return None
    return total + current if seen else None


def _digits_value(text: str) -> float:
    return float(text.replace(",", ""))


def _parse_digit(tok: str) -> tuple[float, float, bool]:
    half = 0.5 if re.search(r"and\s+a\s+half", tok, re.I) else 0.0
    tok = re.sub(r"\s+and\s+a\s+half", "", tok, flags=re.I)
    scale = 1.0
    m = re.search(rf"\s*({'|'.join(_SCALE)})$", tok, re.I)
    if m:
        scale = _SCALE[m.group(1).lower()]
        tok = tok[: m.start()]
    parts = re.split(r"\s*(?:-|to|–|and)\s*", tok.strip())
    nums = [_digits_value(p) for p in parts if p]
    precise = (
        bool(half)
        or any("." in p for p in parts)
        or any(len(p.replace(",", "").rstrip("0")) >= 3 for p in parts)
    )
    lo, hi = min(nums), max(nums)
    return (lo + half) * scale, (hi + half) * scale, precise


def quantities(text: str) -> list[Quantity]:
    """Every quantity in ``text``, with its unit class (``count`` when no unit follows)."""
    out: list[Quantity] = []
    src = unicodedata.normalize("NFKC", text or "")
    for a, b in _QUOTES.items():
        src = src.replace(a, b)
    # "95 out of 100" is a share: read it as a percent.
    src = re.sub(
        r"\b(\d+(?:\.\d+)?)\s+(?:out\s+)?of\s+(?:every\s+)?(100|1,?000)\b",
        lambda m: f"{float(m.group(1)) * 100 / float(m.group(2).replace(',', '')):g} percent",
        src,
    )
    for m in _TOKEN.finditer(src):
        tok = m.group(0)
        vague = precise = False
        if m.group("frac"):
            num, den = re.split(r"[\s-]+", tok.lower(), maxsplit=1)
            n = 1 if num in ("a", "one") else _SMALL[num]
            lo = hi = n / _DENOM[den.strip()]
            precise = True
        elif m.group("digit"):
            if re.match(r"\d{4}$", tok) and 1500 <= int(tok) <= 2100:
                continue  # a year, not an amount
            lo, hi, precise = _parse_digit(tok)
        elif m.group("vague"):
            lo, hi = _VAGUE[tok.lower()]
            vague = True
        elif m.group("word"):
            scale = 1.0
            whole = tok
            if re.search(r"half\s+(?:million|billion)$", tok, re.I):  # "four and a half billion"
                whole, last = tok.rsplit(None, 1)
                scale = _SCALE[last.lower()]
            v = _words_value(re.sub(r"\s+and\s+a\s+half", "", whole, flags=re.I))
            if v is None:
                continue
            if tok.lower() == "one" and not _AFTER_UNIT.match(src[m.end() :]):
                continue  # "one of them", "the one": not an amount
            half = 0.5 if re.search(r"and\s+a\s+half", tok, re.I) else 0.0
            lo = hi = (v + half) * scale
            precise = half > 0
        else:  # "a week", "an hour"
            lo = hi = 1.0
        unit_class, factor = "count", 1.0
        um = _AFTER_UNIT.match(src[m.end() :])
        unit = (um.group("short") or um.group("long")).lower() if um else ""
        if m.group("article") and unit.rstrip("s") in _SEASONS:
            continue  # "a spring peeper", "a winter coat"
        if um and (m.group("digit") or um.group("long")):
            unit_class, factor = _UNITS[unit]
        elif m.group("article"):
            continue
        else:
            um = None
        rest = src[m.end() + (um.end() if um else 0) :]
        before = src[: m.start()].lower()
        hedge_m = _HEDGE.search(before)
        out.append(
            Quantity(
                low=lo * factor,
                high=hi * factor,
                unit_class=unit_class,
                text=tok.strip() + (" " + unit if um else ""),
                hedge=hedge_m.group(1) if hedge_m else "",
                vague=vague,
                precise=precise,
                of=_counted(rest),
            )
        )
    return out


_NOT_A_THING = {"a", "an", "and", "are", "as", "at", "for", "from", "in", "is", "it", "of", "on"}
_NOT_A_THING |= {"or", "than", "that", "the", "their", "they", "to", "was", "were", "with", "more"}


def _stem(word: str) -> str:
    word = word.removesuffix("'s")
    for end in ("ies", "es", "s"):
        if word.endswith(end) and len(word) > len(end) + 2:
            return word[: -len(end)] + ("y" if end == "ies" else "")
    return word


def _counted(rest: str) -> frozenset[str]:
    """The stems of up to three words after a number, stopping at the clause's end."""
    clause = re.split(r"[.,;:!?()]", rest, maxsplit=1)[0]
    near = re.findall(r"[a-z']+", clause.lower())[:3]
    return frozenset(_stem(w) for w in near if w not in _NOT_A_THING)


PLAIN_COUNT = 12


def same_thing(a: Quantity, b: Quantity) -> bool:
    """Whether two quantities can be compared: the same kind of unit, and for a plain count the
    same thing counted ("two front legs" says nothing about "four toes")."""
    if a.unit_class != b.unit_class:
        return False
    return a.unit_class != "count" or bool(a.of & b.of)


def numbers_conflict(sentence: str, statement: str) -> str | None:
    """C3: how a number in the sentence disagrees with the fact's number for the same thing, or
    None. A sentence number the fact has nothing comparable for is not a conflict."""
    have = quantities(statement)
    for q in quantities(sentence):
        rivals = [h for h in have if same_thing(q, h)]
        if rivals and not any(overlaps(q, h) for h in rivals):
            return f'says "{q.text}" where the source says {", ".join(h.text for h in rivals)}'
    return None


def overlaps(a: Quantity, b: Quantity) -> bool:
    """True when sentence quantity ``a`` fits fact quantity ``b`` (same unit class)."""
    if a.unit_class != b.unit_class:
        return False
    alo, ahi = a.as_range()
    blo, bhi = b.as_range(tolerance=0.0 if b.vague else (0.0 if not b.hedge else 0.05))
    return alo <= bhi and blo <= ahi


def telling(q: Quantity) -> bool:
    """An amount someone could get wrong: a measure, a share, or a count too big to see at a
    glance. "Four legs" and "a few" are not."""
    return q.unit_class != "count" or q.high > PLAIN_COUNT


def unbacked_number(sentence: str, statements: list[str]) -> bool:
    """Whether the sentence gives a telling amount that no statement gives for the same thing."""
    have = [h for s in statements for h in quantities(s)]
    return any(telling(q) and not any(same_thing(q, h) for h in have) for q in quantities(sentence))


_COMMON = set(
    """a about after all also an and any are as at be because been but by can could did do does down
    each every for from get gets go goes had has have he her here him his how i if in into is it its
    just like long look looks make makes many may me more most much my no not now of off on one only
    or other our out over she so some such than that the their them then there these they thing this
    those through to too two up us use used very was we were what when where which while who why will
    with would you your""".split()
)


def content_stems(text: str) -> frozenset[str]:
    """The stems of a text's meaningful words, for finding text about the same thing."""
    return frozenset(_stem(w) for w in words(text) if w not in _COMMON and len(w) > 1)
