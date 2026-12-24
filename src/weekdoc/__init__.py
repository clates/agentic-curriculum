"""Structured weeks (WeekDoc): models, hosted-kind registry, storage, rendering."""

from . import art  # noqa: F401
from .kinds import (  # noqa: F401
    ATTACHED_KINDS,
    HEADLESS_PAGE_KINDS,
    HOSTED_KINDS,
    ItemRef,
    UnknownKindError,
    computed_answers,
    is_page,
    item_refs,
)
from . import (  # noqa: F401
    kinds_blocks,
    kinds_classification,
    kinds_comprehension,
    kinds_crafts,
    kinds_fractions,
    kinds_graphs,
    kinds_handwriting,
    kinds_math,
    kinds_ordered,
    kinds_pictures,
    kinds_visual,
)
from .models import (  # noqa: F401
    SCHEMA_VERSION,
    STUDENT_NAME_TOKEN,
    Answer,
    Day,
    GuideBlock,
    GuideDay,
    GuideSummary,
    PrepCheck,
    TeacherGuide,
    WeekDoc,
    Worksheet,
    week_json_schema,
)
from .versioning import (
    MIGRATIONS,
    WeekVersionError,
    load_week,
    migrate_week_data,
)  # noqa: F401, E402
