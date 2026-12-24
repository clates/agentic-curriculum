"""What the fact auditor reported, and what became of it: no model calls, only text and rules.

A *finding* is one claim that is wrong. Each time an audit reports it, that report is kept in
``said``: two reports of the same words in the same place are the same finding. The finding's own
``type``, ``confidence`` and the rest are those of its strongest report.

``outcome``: "open", "fixed", "kept" (the writer says it is right), "not_fixed", "changed" (by the
writer, not audited yet) or "warning" (never needed a fix).
"""

from __future__ import annotations

import re
from typing import Any

from .text_edits import has_quote, label, normalise, places_quoting, quote_key, sentences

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


def is_statement(quote: str) -> bool:
    """A sentence or most of one, which says the same wrong thing wherever it stands. "7" or
    "1 hour 25 minutes" is not: it can be right on the next page."""
    n = len(quote.split())
    return n >= 5 or (n == 4 and quote.rstrip(" \"'”’").endswith((".", "!", "?")))


def _told_as_wrong(doc: dict[str, Any], pointer: str) -> bool:
    """In a teacher-guide callout that names a wrong idea so the parent can watch for it."""
    m = re.match(r"/teacher_guide/days/(\d+)/blocks/(\d+)/", pointer)
    if not m:
        return False
    block = doc["teacher_guide"]["days"][int(m.group(1))]["blocks"][int(m.group(2))]
    return block.get("style") == "misconception"


def _named(pointer: str, where: str) -> bool:
    """Whether ``where`` names the field, with or without the pointer's leading slash."""
    return bool(re.search(rf"(?<!\w)(?<!\w/){re.escape(pointer.lstrip('/'))}(?![\w/])", where))


def _fits(where: str, name: str) -> int:
    """How well a place in words ("Thursday worksheet 1 answer key") fits a field's label."""
    where, name = where.casefold(), name.casefold()
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    score = sum(1 for d in days if d in where and d in name)
    kinds = (("key", "answer key"), ("guide", "teacher guide"), ("prep", "prep check"))
    return score + sum(1 for said, known in kinds if (said in where) == (known in name))


def locate(doc: dict[str, Any], quote: str, where: str) -> tuple[list[str], bool]:
    """The fields a report is about, and whether every one of them has to change.

    A statement is wrong in every field that holds it. A short quote is wrong only where the
    auditor says; when that leaves several fields and no way to tell, changing one is enough."""
    hits = [p for p, _ in places_quoting(doc, quote)]
    named = [p for p in hits if _named(p, where)]
    if is_statement(quote):
        said = [p for p in hits if p in named or not _told_as_wrong(doc, p)]
        return said or hits, True
    if named or len(hits) < 2:
        return named or hits, True
    fit = {p: _fits(where, label(doc, p)) for p in hits}
    best = [p for p in hits if fit[p] == max(fit.values())]
    return best, len(best) == 1


def _holders(text: str, quote: str) -> list[str]:
    """The sentences of ``text`` that hold ``quote``; the whole text when no single one does."""
    if not has_quote(text, quote):
        return []
    found = [normalise(s) for s in sentences(text) if has_quote(s, quote)]
    return found or [normalise(text)]


def report_from(doc: dict[str, Any], fields: dict[str, str], raw: dict[str, Any]) -> Report:
    """An auditor's finding with its place: ``at`` (the fields), ``every`` (see ``locate``),
    ``stood`` (the sentences that held the words, to see later whether they changed) and
    ``spared`` (fields that hold them but do not need to change)."""
    at, every = locate(doc, raw["quote"], raw["where"])
    stood = sorted({s for p in at for s in _holders(fields[p], raw["quote"])})
    spared = [p for p, _ in places_quoting(doc, raw["quote"]) if p not in at]
    return {**raw, "at": at, "every": every, "stood": stood, "spared": spared}


def words_changed(report: Report, fields: dict[str, str], edited: bool) -> bool:
    """Whether the words a report is about are gone: every sentence that held them reads
    differently now, in every place. An edit beside them does not count. Words that could not be
    found in the week count as changed when the writer changed something for them."""
    if not report["at"]:
        return edited

    def stands(text: str) -> bool:
        return any(s in report["stood"] for s in _holders(text, report["quote"]))

    if is_statement(report["quote"]):
        # Anywhere, not only where it was: a repaired day can move its fields.
        return not any(stands(t) for p, t in fields.items() if p not in report["spared"])
    gone = [not stands(fields.get(p, "")) for p in report["at"]]
    return all(gone) if report["every"] else any(gone)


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
    top = min(f["said"], key=lambda r: (TYPES.index(r["type"]), SURE.index(r["confidence"])))
    f.update({k: top[k] for k in ("type", "confidence", "audience", "quote", "where", "why")})
    f["at"] = sorted({p for r in f["said"] for p in r["at"]})
    f["label"] = label(doc, top["at"][0]) if top["at"] else top["where"] or "somewhere in the week"
    f["needs_fix"] = any(needs_fix(r) for r in f["said"])


def merge(
    findings: list[Finding],
    reports: list[Report],
    doc: dict[str, Any],
    fields: dict[str, str],
    edited: set[int],
) -> list[Finding]:
    """The findings after one more audit. ``edited`` holds the ``id()`` of each finding the
    writer changed something for since the last one."""
    changed = {
        id(f): all(words_changed(r, fields, id(f) in edited) for r in f["said"]) for f in findings
    }
    raised: set[int] = set()
    out = list(findings)
    for r in reports:
        f = next((f for f in out if any(same_claim(s, r, fields) for s in f["said"])), None)
        if f is None:
            f = {"audit": r["audit"], "said": [r], "outcome": "", "note": "", "changes": []}
            out.append(f)
        elif changed.pop(id(f), False):
            f["said"], f["outcome"] = [r], "open"  # new words: the verdict on the old is past
        else:
            f["said"].append(r)
        refresh(f, doc)
        if not f["needs_fix"]:
            f["outcome"] = "warning"
        elif f["outcome"] != "kept":
            f["outcome"], f["note"] = "open", ""
        raised.add(id(f))
    for f in findings:
        if id(f) in raised or f["outcome"] in ("fixed", "warning"):
            continue
        # A contradiction can be settled on its other side, when the writer saw to it.
        other_side = f["type"] == "inconsistent" and (id(f) in edited or f["outcome"] == "kept")
        if changed[id(f)] or other_side:
            f["note"] = f["note"] if f["outcome"] == "kept" else ""
            f["outcome"] = "fixed"
        elif f["outcome"] == "changed":
            f["outcome"], f["note"] = "not_fixed", "Some of its words still stand in the week."
    # A doubt about words that are gone is no longer worth a look.
    return [
        f
        for f in out
        if f["outcome"] != "warning" or id(f) in raised or places_quoting(doc, f["quote"])
    ]


# ── what is left ──


def is_open(f: Finding) -> bool:
    return f["needs_fix"] and f["outcome"] != "fixed"


def _child_sees(report: Report) -> bool:
    if not report["at"]:
        return report["audience"] == "child"
    return any(re.match(r"/days/\d+/(title|worksheets/\d+/data)", p) for p in report["at"])


def holds_week(f: Finding) -> bool:
    """Whether an open finding keeps the week from the family: anything false, and anything the
    child reads that is surely misleading. A false one the auditor had only low confidence in,
    and that the writer kept with a reason, does not."""
    if not is_open(f):
        return False
    if any(
        r["type"] == "misleading" and r["confidence"] == "high" and _child_sees(r)
        for r in f["said"]
    ):
        return True
    false = [r for r in f["said"] if r["type"] == "false"]
    doubtful = f["outcome"] == "kept" and all(r["confidence"] == "low" for r in false)
    return bool(false) and not doubtful
