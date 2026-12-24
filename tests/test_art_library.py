"""The picture library: every drawing is there, clean, named and found by its name."""

from __future__ import annotations

import importlib.util
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from weekdoc import art
from weekdoc.art.moon import PHASES, shadow_path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "build_art_library", ROOT / "scripts" / "build_art_library.py"
)
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

FILES = sorted(art.ART_DIR.glob("*/*.svg"))
STAGES = {
    "frog-eggs", "tadpole", "tadpole-back-legs", "froglet", "frog", "butterfly-eggs",
    "caterpillar", "chrysalis", "butterfly", "seed", "seed-with-root", "sprout", "young-plant",
    "flowering-plant", "egg", "hatching-chick", "chick", "hen",
}  # fmt: skip


def test_the_library_covers_what_weeks_are_about():
    assert 250 <= len(art.pictures()) <= 360
    assert STAGES <= set(art.pictures())
    names = [p.name for p in art.pictures().values()]
    assert len(set(names)) == len(names), "two pictures with one text alternative"
    for p in art.pictures().values():
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", p.id) and p.name and p.category
        assert p.spot in ("sky", "ground", "water")
        assert not p.id.endswith("-c")  # that ending marks the color version on a page


def test_every_picture_has_both_versions_and_no_file_is_left_over():
    for folder in ("outline", "color"):
        assert {f.stem for f in (art.ART_DIR / folder).glob("*")} == set(art.pictures())


@pytest.mark.parametrize("folder", ["outline", "color"])
def test_the_committed_files_are_clean(folder):
    """The cleaner accepts its own output, and nothing but plain shapes is in it."""
    for path in (art.ART_DIR / folder).glob("*.svg"):
        text = path.read_text()
        build.clean(text.encode())
        assert not re.search(r"script|href|style|url\(|<image|<text|on\w+=|data:|<!", text), path
        ET.fromstring(text)


@pytest.mark.parametrize(
    "inside",
    [
        "<script>alert(1)</script>",
        '<a href="https://example.com"><path d="M0 0"/></a>',
        '<image href="data:image/png;base64,AA"/>',
        '<path d="M0 0" style="fill:url(#x)"/>',
        '<path d="M0 0" onclick="x()"/>',
        '<path d="M0 0" fill="url(#x)"/>',
        "<foreignObject/>",
        "<style>*{}</style>",
        '<use href="#x"/>',
    ],
)
def test_the_cleaner_refuses_anything_but_shapes(inside):
    raw = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72">{inside}</svg>'
    with pytest.raises(build.Unsafe):
        build.clean(raw.encode())
    with pytest.raises(build.Unsafe):
        build.clean(b'<!DOCTYPE svg [<!ENTITY a "b">]>' + raw.encode())


def test_cleaning_keeps_what_a_shape_inherits_from_its_groups():
    raw = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72"><g fill="#ff0000" '
        'transform="translate(1 2)"><rect x="1.23456" width="3" height="4"/></g></svg>'
    )
    assert '<rect x="1.23" width="3" height="4" transform="translate(1 2)" fill="#ff0000"' in (
        build.clean(raw.encode())
    )


@pytest.mark.parametrize(
    "asked, got",
    [
        ("frog", "frog"),
        ("Frogs", "frog"),
        ("sparrow", "bird"),
        ("butterflies", "butterfly"),
        ("red apple", "apple"),
        ("buterfly", "butterfly"),
        ("frogspawn", "frog-eggs"),
        ("leaves", "leaf"),
        ("full moon", "moon-full"),
        ("boat", "sailboat"),
        ("small brown bird", "bird"),
        ("fall leaf", "leaf"),
        # Close in spelling or in its last word, and another thing altogether.
        ("robin", None),
        ("newt", None),
        ("slug", None),
        ("sea star", None),
        ("baseball bat", None),
        ("guinea pig", None),
        ("bladder", None),
        ("flour", None),
        ("beard", None),
        ("coast", None),
        ("river bank", None),
        ("quantum flux", None),
        ("bagpipes", None),
        ("", None),
    ],
)
def test_a_picture_is_found_by_the_closest_name(asked, got):
    found = art.find(asked)
    assert (found.id if found else None) == got


SEVERAL = {
    "cherries", "beans", "socks", "mittens", "paw-prints", "footprints", "fallen-leaves",
    "pyramid", "houses", "books", "cattails", "paper-money", "brick",
}  # fmt: skip


def test_drawings_of_several_things_are_marked_and_a_leaf_is_one_leaf():
    several = {p.id for p in art.pictures().values() if p.several}
    assert SEVERAL <= several and "leaf" not in several and "nest-with-eggs" not in several
    for i in several:
        assert f"{i}*" in art.menu()


@pytest.mark.parametrize(
    "name, picture, among",
    [
        ("trees", "evergreen-tree", True),
        ("birds", "owl", True),
        ("small birds", "duck", True),
        ("fish", "tropical-fish", True),
        ("eggs", "nest-with-eggs", True),
        ("animals", "frog", True),
        ("clouds", "rain-cloud", True),
        ("leaves", "maple-leaf", True),
        ("mice", "mouse", True),
        ("raindrops", "rain-cloud", True),
        ("raindrops", "umbrella", True),
        ("water drops", "rain-cloud", True),
        ("snowflakes", "snow-cloud", True),
        ("lightning bolts", "storm-cloud", True),
        ("treetops", "evergreen-tree", True),
        ("goldfish", "tropical-fish", True),
        ("ladybugs", "beetle", False),
        ("beetles", "ladybug", True),
        ("seashells", "snail", True),
        ("spiderwebs", "spider-web", True),
        ("berries", "strawberry", True),
        ("ducklings", "duck", True),
        ("firetrucks", "fire-engine", True),
        ("mammals", "whale", True),
        ("reptiles", "turtle", True),
        ("wheels", "bicycle", True),
        ("clocks", "school", True),
        ("cacti", "desert", True),
        # Leaves are part of other drawings.
        ("leaves", "flower", True),
        ("leaves", "sunflower", True),
        ("leaves", "seedling", True),
        ("leaves", "sprout", True),
        ("leaves", "young-plant", True),
        ("flowers", "leaf", False),
        # Spiders, worms and snails are not insects.
        ("insects", "ant", True),
        ("insects", "ladybug", True),
        ("insects", "spider", False),
        ("insects", "worm", False),
        ("insects", "snail", False),
        ("spiders", "ant", False),
        ("ducks", "owl", False),
        ("nests", "egg", False),
        ("birds", "butterfly", False),
    ],
)
def test_what_a_child_could_count_among_what(name, picture, among):
    assert bool(art.names(name) & art.counts_as(art.pictures()[picture])) is among


def test_a_page_names_its_pictures_and_the_document_holds_each_once():
    frog, sun = art.pictures()["frog"], art.pictures()["sun"]
    page = art.image(frog, 40) * 3 + art.image(frog, 40, color=True) + art.use(sun, 0, 0, 9)
    assert page.count('aria-label="frog"') == 4
    defs = art.definitions(page)
    assert defs.count("<symbol") == 3
    assert all(f'<symbol id="art-{i}"' in defs for i in ("frog", "frog-c", "sun"))
    assert art.definitions("<p>no pictures</p>") == "" and not art.uses_art("<p></p>")
    assert 'aria-hidden="true"' in art.use(sun, 0, 0, 9, label=None)


def test_the_menu_lists_every_id_once_and_stays_short():
    menu = art.menu()
    ids = re.findall(r"[a-z0-9-]+", re.sub(r"\([^)]*\)|^[a-z]+:|\*", "", menu, flags=re.M))
    assert sorted(ids) == sorted(art.pictures())
    assert len(menu) < 5000


# ── the Moon ──


def _dark_at(phase: int, x: float) -> bool:
    """Whether the point ``x`` (-1 to 1) across the middle of the Moon's face is dark, read off
    the path itself: the dark part lies between the limb and the edge of the light."""
    path = shadow_path(0, 0, 100, phase)
    if not path:
        return False
    arcs = re.findall(r"A([\d.]+) 100 0 (\d) (\d)", path)
    if len(arcs) == 2 and arcs[0][1] == "1":
        return True
    limb = -100 if arcs[0][2] == "0" else 100  # sweep 0 from top to bottom goes round the left
    edge = 0.0
    if len(arcs) == 2:  # bottom to top: sweep 0 passes the right, sweep 1 the left
        edge = float(arcs[1][0]) * (1 if arcs[1][2] == "0" else -1)
    return min(limb, edge) < x * 100 < max(limb, edge)


def test_the_moon_lights_up_from_the_right_and_darkens_from_the_right():
    dark = {
        name: (_dark_at(i, -0.9), _dark_at(i, 0), _dark_at(i, 0.9)) for i, name in enumerate(PHASES)
    }
    assert dark["new moon"] == (True, True, True)
    assert dark["waxing crescent"] == (True, True, False)
    assert dark["first quarter"][0::2] == (True, False)
    assert dark["waxing gibbous"] == (True, False, False)
    assert dark["full moon"] == (False, False, False)
    assert dark["waning gibbous"] == (False, False, True)
    assert dark["third quarter"][0::2] == (False, True)
    assert dark["waning crescent"] == (False, True, True)


def test_the_moon_pictures_are_the_eight_phases():
    ids = [i for i in art.pictures() if i.startswith("moon-")]
    assert len(ids) == len(PHASES)
    for i, name in zip(ids, PHASES, strict=True):
        assert name.split()[0] in art.pictures()[i].name
        shade = shadow_path(36, 36, 27, PHASES.index(name))
        assert not shade or shade in (art.ART_DIR / "outline" / f"{i}.svg").read_text()


def test_the_licence_and_the_credit_ship_with_the_drawings():
    assert "Attribution-ShareAlike 4.0" in (art.ART_DIR / "LICENSE-CC-BY-SA-4.0.txt").read_text()
    assert "OpenMoji" in art.CREDIT and "CC BY-SA 4.0" in art.CREDIT


def test_every_drawing_has_its_ink_measured():
    for picture in art.pictures().values():
        x, y, wide, high = art.ink(picture)
        assert 0 <= x < x + wide <= 72 and 0 <= y < y + high <= 72, picture.id


def test_the_measured_ink_matches_the_drawings():
    pytest.importorskip("playwright")
    from authoring.page_check import chromium_measurer

    if chromium_measurer() is None:
        pytest.skip("Playwright with Chromium is not installed")
    spec = importlib.util.spec_from_file_location(
        "measure_art", ROOT / "scripts" / "measure_art.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    for name, box in script.measure().items():
        assert box == pytest.approx(art.ink(art.pictures()[name]), abs=0.6), name
