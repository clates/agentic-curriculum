"""Prompt assembly from the versioned files in ``prompts/`` (M3.1).

Every run records ``prompt_version`` (the VERSION file) and ``prompt_hash`` (a hash of every
asset that went into the prompts, so an edit without a version bump is still visible in the run
record). Student data enters ONLY through ``ModelStudentContext.prompt_json()``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from . import catalog
from .catalog import PROMPTS_DIR
from .context import ModelStudentContext
from .standards import Standard
from weekdoc import art, is_page

ASSET_FILES = (
    "system.md",
    "rules.md",
    "plan_task.md",
    "week_task.md",
    "plan_ladder_task.md",
    "day_task.md",
    "week_parts_task.md",
    "reference_intro.md",
    "pictures_intro.md",
    "reference_example.json",
    "kind_purposes.json",
    "kind_ref_patterns.json",
)


def _read(name: str) -> str:
    return (PROMPTS_DIR / name).read_text(encoding="utf-8").strip()


def prompt_version() -> str:
    return _read("VERSION")


def prompt_hash() -> str:
    digest = hashlib.sha256()
    for name in ASSET_FILES:
        digest.update(name.encode())
        digest.update((PROMPTS_DIR / name).read_bytes())
    for path in sorted((PROMPTS_DIR / "kind_examples").glob("*.json")):
        digest.update(f"kind_examples/{path.name}".encode())
        digest.update(path.read_bytes())
    digest.update(art.menu().encode())
    return digest.hexdigest()[:16]


def student_block(student: ModelStudentContext, topic: str, standards: list[Standard]) -> str:
    lines = "\n".join(f"- {s.standard_id}: {s.description}" for s in standards)
    return (
        "STUDENT (the only personal data you get):\n"
        + json.dumps(student.prompt_json(), ensure_ascii=False)
        + f"\n\nTOPIC: {topic.strip()}\n\nSTANDARDS (use ONLY these ids, character for character):\n"
        + lines
    )


def reference_block() -> str:
    """An excerpt of the reference week: its outline, one page, one check and one guide day.

    The file is a whole WeekDoc so it can be read, validated and rendered like any other week.
    """
    ref = json.loads(_read("reference_example.json"))

    def shown(w: dict) -> str:
        page = w["id"] + "=" + w["kind"]
        return page if is_page(w["kind"]) else f"{page} (card at the foot of a page)"

    lines = [
        f"  {d['day']}: {d['title']}  "
        f"[{', '.join(shown(w) for w in d['worksheets'])}]"
        f"  standards={d['standards']}"
        for d in ref["days"]
    ]
    guide = ref["teacher_guide"]
    return (
        _read("reference_intro.md")
        + "\n"
        + "\n".join(lines)
        + "\nEach day prints 2 or 3 pages: one readingWorksheet (the daily lesson) and one or two "
        "activity pages chosen for what that day teaches; a doingCard is not a page. Friday is a "
        "capstone. A Parent Prep Sheet of about 10 quick checks; a teacher guide with answer keys. "
        "Pick each day's kinds for its skill, not this outline: the SCHEMAS step shows an example "
        "page for many kinds.\n\nExample readingWorksheet (grade 2 level, for shape and quality only):\n"
        + json.dumps(ref["days"][0]["worksheets"][0], ensure_ascii=False)
        + "\n\nExample week materials (what to gather for the whole week):\n"
        + json.dumps(ref["materials"], ensure_ascii=False)
        + "\n\nExample prep check:\n"
        + json.dumps(ref["prep_checks"][0], ensure_ascii=False)
        + "\n\nExample teacher_guide day:\n"
        + json.dumps(guide["days"][0], ensure_ascii=False)
        + "\nTeacher guide summary shape:\n"
        + json.dumps(guide["summary"], ensure_ascii=False)
    )


@dataclass(frozen=True)
class Prompts:
    system: str
    common: str  # identical for both steps: student, standards, reference, rules
    version: str
    hash: str

    def plan_messages(self, by_day: bool = False) -> list[dict[str, str]]:
        """The plan brief. ``by_day`` adds what a week written one day at a time needs from
        its plan: the style sheet, the callbacks, and every standard placed on a day."""
        extra = f"\n\n{_read('plan_ladder_task.md')}" if by_day else ""
        user = (
            f"{self.common}\n\nKIND MENU (the only kinds that exist; one line each):\n"
            f"{catalog.kind_menu()}\n\n{_read('plan_task.md')}{extra}"
        )
        return [{"role": "system", "content": self.system}, {"role": "user", "content": user}]

    def day_messages(
        self, plan_json: str, kinds: list[str], student: ModelStudentContext
    ) -> list[dict[str, str]]:
        """The brief every day of a day-by-day week shares, word for word: system, student,
        standards, reference, rules, the plan (with its style sheet) and the kinds' schemas.
        Each day's call adds only ``day_ask`` after it, so a provider can cache all of this."""
        task = _read("day_task.md").replace("<<grade_label>>", student.grade_label)
        user = (
            f"{self.common}\n\nYOUR PLAN FROM STEP 1 (follow it):\n{plan_json}\n\n"
            f"SCHEMAS for the kinds in your plan:\n{catalog.kind_blocks(kinds)}\n\n{task}"
        )
        return [{"role": "system", "content": self.system}, {"role": "user", "content": user}]

    def week_messages(
        self, plan_json: str, kinds: list[str], student: ModelStudentContext
    ) -> list[dict[str, str]]:
        task = _read("week_task.md").replace("<<grade_label>>", student.grade_label)
        user = (
            f"{self.common}\n\nYOUR PLAN FROM STEP 1 (follow it):\n{plan_json}\n\n"
            f"SCHEMAS for the kinds in your plan:\n{catalog.kind_blocks(kinds)}\n\n{task}"
        )
        return [{"role": "system", "content": self.system}, {"role": "user", "content": user}]


def day_ask(day: str, note: str | None = None) -> dict[str, str]:
    """The one message that differs between the days' calls: which day to write."""
    text = f"Write {day} now: the day, its guide day and its two prep checks, for {day} only."
    if note:
        text += f"\n\nYour last reply for {day} was rejected: {note}. Write {day} again."
    return {"role": "user", "content": text}


def week_parts_ask(schema_hint: str | None = None) -> dict[str, str]:
    """The message that asks for the week's own parts (title, guide summary...)."""
    text = _read("week_parts_task.md")
    if schema_hint:
        text += f"\n\nThe reply matches this JSON Schema:\n{schema_hint}"
    return {"role": "user", "content": text}


def build_prompts(student: ModelStudentContext, topic: str, standards: list[Standard]) -> Prompts:
    common = "\n\n".join(
        [
            student_block(student, topic, standards),
            reference_block(),
            _read("rules.md"),
            f"{_read('pictures_intro.md')}\n{art.menu()}",
        ]
    )
    return Prompts(
        system=_read("system.md"), common=common, version=prompt_version(), hash=prompt_hash()
    )
