"""What the fact auditor reported, and what became of it: no model calls, only text and rules.

A *finding* is one claim that is wrong. Each time an audit reports it, that report is kept in
``said``: two reports of the same words in the same place are the same finding. The finding's own
``type``, ``confidence`` and the rest are those of its strongest report.

``outcome``: "open", "fixed", "kept" (the writer says it is right), "not_fixed", "changed" (by the
writer, not audited yet) or "warning" (nothing more to do, but the admin should know).
"""

from __future__ import annotations

import re
from typing import Any

from .audit_places import day_of, places_meant, pointers_named
from .text_edits import (
    bare,
    has_quote,
    label,
    normalise,
    places_quoting,
    quote_key,
    sentences,
    text_fields,
)

TYPES = ("false", "misleading", "inconsistent", "gives_away")  # the strongest first
SURE = ("high", "medium", "low")
Finding = dict[str, Any]
Report = dict[str, Any]


def needs_fix(report: Report) -> bool:
    """Whether a report goes back to the writer: anything false, and anything misleading or
    inconsistent the auditor is at least fairly sure of."""
    if report["type"] == "gives_away":
        return False
    return report["type"] == "false" or report["confidence"] != "low"


# ── where the words are ──


def is_statement(quote: str, fields: dict[str, str]) -> bool:
    """A sentence or most of one, which says the same wrong thing wherever it stands: five words
    or more, or a whole sentence of a field ("Spiders are insects."). "7", "1 hour 25 minutes" or
    a short answer is not: it can be right on the next page."""
    words, want = len(quote.split()), bare(quote)
    if words >= 5:
        return True
    for p, text in fields.items():
        for s in sentences(text):
            if bare(s) != want:
                continue
            ends = s.rstrip(" \"'”’)").endswith((".", "!", "?"))
            if words >= 2 and ends and not re.fullmatch(r"[\d\W]+", want):
                return True
            if words >= 3 and not re.search(r"\d", want) and "/answers/" not in p:
                return True
    return False


def _told_as_wrong(doc: dict[str, Any], pointer: str) -> bool:
    """In a teacher-guide callout that names a wrong idea so the parent can watch for it."""
    m = re.match(r"/teacher_guide/days/(\d+)/blocks/(\d+)/", pointer)
    if not m:
        return False
    block = doc["teacher_guide"]["days"][int(m.group(1))]["blocks"][int(m.group(2))]
    return block.get("style") == "misconception"


def locate(doc: dict[str, Any], quote: str, where: str, places: int = 1) -> tuple[list[str], bool]:
    """The fields a report is about, every one of which has to change, and whether that is clear.

    A statement is wrong in every field that holds it. A short quote is wrong only where the
    auditor says (``audit_places``); when that does not single a field out, all it could mean
    count; so they do when it counted more ``places`` than it named. A quote that is nowhere was not copied exactly: then it is the fields ``where`` names
    by pointer, if any."""
    fields = dict(text_fields(doc))
    hits = [p for p in fields if has_quote(fields[p], quote)]
    if not hits:
        return pointers_named(fields, where), True
    if is_statement(quote, fields):
        named = pointers_named(hits, where)
        said = [p for p in hits if p in named or not _told_as_wrong(doc, p)]
        return said or hits, True
    at, clear = places_meant(doc, hits, where)
    return (hits, False) if places > len(at) and len(hits) > len(at) else (at, clear)


def _reaches_child(doc: dict[str, Any], pointer: str, quote: str) -> bool:
    """Whether the child reads these words, or hears the parent read them out."""
    if re.match(r"/((packet_)?title$|days/\d+/(title$|worksheets/\d+/data/))", pointer):
        return True
    m = re.match(r"/teacher_guide/days/(\d+)/blocks/(\d+)/", pointer)
    if m:
        block = doc["teacher_guide"]["days"][int(m.group(1))]["blocks"][int(m.group(2))]
        return block.get("style") == "say"
    if pointer.startswith("/prep_checks/"):
        lines = dict(text_fields(doc))[pointer].splitlines()
        read_out = [ln[m.start() :] for ln in lines if (m := re.search(r"\bsay:", ln, re.I))]
        return any(has_quote(ln, quote) for ln in read_out)
    return False


def report_from(doc: dict[str, Any], fields: dict[str, str], raw: dict[str, Any]) -> Report:
    """An auditor's finding with what tells later whether its words are gone: ``at`` (see
    ``locate``), ``clear`` (whether the auditor singled them out), ``quoted`` (False when the words are not in the week as given), ``statement``,
    ``was`` (those fields' text) and ``spared`` (fields that hold the words but need not change);
    and ``child_sees``."""
    at, clear = locate(doc, raw["quote"], raw["where"], raw["places"])
    holding = [p for p in fields if has_quote(fields[p], raw["quote"])]
    heard = any(_reaches_child(doc, p, raw["quote"]) for p in at)
    return {
        **raw,
        "at": at,
        "clear": clear,
        "quoted": bool(holding),
        "statement": is_statement(raw["quote"], fields),
        "was": {p: bare(fields[p]) for p in at},
        "spared": [p for p in holding if p not in at],
        "child_sees": heard if at else raw["audience"] == "child",
    }


def words_gone(report: Report, fields: dict[str, str], touched: set[str]) -> bool:
    """Whether the words a report is about are out of the week, in every place. Punctuation, case
    and spacing are no change, nor is a longer sentence around the same words. ``touched``: the
    fields the writer has edited. Whatever is unclear is not gone."""
    if not report["at"]:
        return False
    if report["quoted"] and report["statement"]:
        # Anywhere, not only where it was: a repaired day can move its fields.
        return not any(
            has_quote(t, report["quote"]) for p, t in fields.items() if p not in report["spared"]
        )
    if not set(report["at"]) <= touched & fields.keys():
        return False  # a short quote or a paraphrase: only an edit of its own fields can tell
    if report["quoted"]:
        return not any(has_quote(fields[p], report["quote"]) for p in report["at"])
    return all(bare(fields[p]) != report["was"][p] for p in report["at"])


def copies(f: Finding, fields: dict[str, str]) -> list[str]:
    """The other fields that hold a short answer the finding is or was about, as the week is now.
    They may be right there, and nothing requires them to change."""
    return [
        p
        for p, text in fields.items()
        if p not in f["at"] and any(has_quote(text, words) for words in f.get("short", []))
    ]


def copies_left(f: Finding, doc: dict[str, Any], fields: dict[str, str]) -> str:
    """The copies still on the day of a finding that is settled, named for the admin, each with
    the writer's reason when it gave one; or ""."""
    if is_open(f):
        return ""
    days = {day_of(doc, p) for p in f["at"]}
    names = []
    for p in copies(f, fields):
        if day_of(doc, p) in days:
            reason = f.get("left", {}).get(p)
            names.append(label(doc, p) + (f" (the writer: {reason})" if reason else ""))
    return "; ".join(dict.fromkeys(names))


def explained(f: Finding, doc: dict[str, Any], fields: dict[str, str], touched: set[str]) -> str:
    """For a short quote in several places when nobody can tell which is wrong: why the finding is
    settled, or "". The writer must have changed at least one and given its reason for each of the
    others (``left``)."""
    if any(r["clear"] or r["statement"] or not r["quoted"] for r in f["said"]):
        return ""
    changed = {
        p for p in f["at"]
        if p in touched & fields.keys()
        and not any(has_quote(fields[p], r["quote"]) for r in f["said"])
    }  # fmt: skip
    others = [p for p in f["at"] if p not in changed]
    reasons = f.get("left", {})
    if not changed or not others or not all(reasons.get(p) for p in others):
        return ""
    why = " ".join(dict.fromkeys(f"{label(doc, p)}: {reasons[p]}" for p in others))
    return (
        f"The writer changed {len(changed)} of the {len(f['at'])} places and kept the rest: {why}"
    )


def settle_explained(
    findings: list[Finding],
    doc: dict[str, Any],
    fields: dict[str, str],
    touched: set[str],
    audits: int,
) -> None:
    """Make a warning of each open finding that is ``explained``, once an audit has read the
    changed week and not raised it again."""
    for f in findings:
        if is_open(f) and max(r["audit"] for r in f["said"]) < audits:
            why = explained(f, doc, fields, touched)
            if why:
                f["outcome"], f["note"] = "warning", why


# ── one finding from several reports ──


def _span(text: str, quote: str) -> tuple[int, int] | None:
    text, want = normalise(text), quote_key(quote)
    start = text.find(want)
    return (start, start + len(want)) if want and start >= 0 else None


def same_claim(a: Report, b: Report, fields: dict[str, str]) -> bool:
    """The same words, or overlapping words, in the same place. ``fields`` is the week as it is
    now; an earlier report's words may have changed since, and then a sentence and most of the
    same sentence are the same claim."""
    qa, qb = quote_key(a["quote"]), quote_key(b["quote"])
    shared = set(a["at"]) & set(b["at"])
    if shared and qa == qb:
        return True
    for p in shared:
        sa, sb = _span(fields.get(p, ""), a["quote"]), _span(fields.get(p, ""), b["quote"])
        if sa and sb:
            overlap = min(sa[1], sb[1]) - max(sa[0], sb[0])
            if overlap * 2 >= min(sa[1] - sa[0], sb[1] - sb[0]):
                return True
    if a["at"] and b["at"] and not shared:
        return False
    short, long = sorted((qa, qb), key=len)
    return len(short.split()) >= 4 and short in long


def refresh(f: Finding, doc: dict[str, Any]) -> None:
    """Set the finding's own fields from its strongest report."""
    top = min(  # the latest, of two as strong: it quotes the words as they stand
        f["said"],
        key=lambda r: (
            TYPES.index(r["type"]),
            SURE.index(r["confidence"]),
            -r["audit"],
            not r["quoted"],
        ),
    )
    f.update({k: top[k] for k in ("type", "confidence", "audience", "quote", "where", "why")})
    f["at"] = sorted({p for r in f["said"] for p in r["at"]})
    f["label"] = label(doc, top["at"][0]) if top["at"] else top["where"] or "somewhere in the week"
    f["needs_fix"] = any(needs_fix(r) for r in f["said"])


def merge(
    findings: list[Finding],
    reports: list[Report],
    doc: dict[str, Any],
    fields: dict[str, str],
    touched: set[str],
    edited: set[int],
) -> list[Finding]:
    """The findings after one more audit. ``touched``: the fields the writer has edited so far.
    ``edited``: the ``id()`` of each finding it changed something for since the last audit."""
    gone = {id(f): all(words_gone(r, fields, touched) for r in f["said"]) for f in findings}
    raised: set[int] = set()
    out = list(findings)
    for r in reports:
        f = next((f for f in out if any(same_claim(s, r, fields) for s in f["said"])), None)
        if f is None:
            f = {"audit": r["audit"], "said": [r], "outcome": "", "note": "", "changes": []}
            out.append(f)
        elif gone.pop(id(f), False):
            f["said"], f["outcome"] = [r], "open"  # new words: the verdict on the old is past
        else:
            f["said"].append(r)
        if r["quoted"] and not r["statement"]:
            f["short"] = list(dict.fromkeys([*f.get("short", []), r["quote"]]))
        refresh(f, doc)
        if not f["needs_fix"]:
            f["outcome"] = "warning"
        elif f["outcome"] != "kept":
            f["outcome"], f["note"] = "open", ""
        raised.add(id(f))
    for f in findings:
        if id(f) in raised or f["outcome"] in ("fixed", "warning"):
            continue
        kept, false = f["outcome"] == "kept", f["type"] == "false"
        if kept and not false and (gone[id(f)] or f["type"] == "inconsistent"):
            f["outcome"], f["note"] = "warning", f"The writer kept it: {f['note']}"
        elif gone[id(f)]:
            f["outcome"], f["note"] = "fixed", ""
        elif f["type"] == "inconsistent" and id(f) in edited:
            f["outcome"], f["note"] = "warning", "The writer changed another place to match it."
        elif f["outcome"] == "changed":
            f["outcome"], f["note"] = "not_fixed", "Some of its words still stand in the week."
    # A doubt about words that are gone is no longer worth a look.
    return [
        f
        for f in out
        if f["outcome"] != "warning"
        or f["needs_fix"]
        or id(f) in raised
        or places_quoting(doc, f["quote"])
    ]


# ── what is left ──


def is_open(f: Finding) -> bool:
    return f["needs_fix"] and f["outcome"] not in ("fixed", "warning")


def holds_week(f: Finding) -> bool:
    """Whether an open finding keeps the week from the family: anything false, and anything the
    child reads or hears that is surely misleading. A false one the auditor had only low confidence in,
    and that the writer kept with a reason, does not."""
    if not is_open(f):
        return False
    if any(
        r["type"] == "misleading" and r["confidence"] == "high" and r["child_sees"]
        for r in f["said"]
    ):
        return True
    false = [r for r in f["said"] if r["type"] == "false"]
    doubtful = f["outcome"] == "kept" and all(r["confidence"] == "low" for r in false)
    return bool(false) and not doubtful
