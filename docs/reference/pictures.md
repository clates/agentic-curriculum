# Pictures: the library and the picture pages

The drawings a hosted week may print, and the worksheet kinds made of them. Code:
`src/weekdoc/art/` (library), `src/weekdoc/kinds_pictures.py` (data and answers),
`src/picture_pages.py` (layout).

## The library

352 drawings, each as an outline to color (`outline/<id>.svg`) and in color
(`color/<id>.svg`), listed in `src/weekdoc/art/index.json`.

| Category | Drawings |
|---|---|
| animals | 41 |
| birds | 17 |
| sea | 11 |
| bugs | 13 |
| plants | 24 |
| food | 42 |
| weather | 18 |
| space | 19 |
| tools | 30 |
| vehicles | 17 |
| people | 17 |
| places | 25 |
| body | 15 |
| things | 42 |
| history | 14 |
| stages | 7 |

Fields of an entry in `index.json`:

| Field | Meaning |
|---|---|
| `id` | What a week writes. Stable: a stored week refers to it |
| `code` | The OpenMoji file it comes from. Absent on our own drawings |
| `name` | What it shows, in plain words. Also its text alternative on the page |
| `category`, `words` | Its line in the author's menu; other names that find it |
| `spot` | Where it stands in a scene: `sky`, `water`, or the ground when absent |
| `alike` | Drawings with the same value are too alike to tell apart on one page |
| `note` | What it really shows, where that could mislead. The fact audit reads it |
| `menu` | A few words of the note that the author's prompt carries |

Drawn for this project (28): `seed`, `seed-with-root`, `sprout`, `young-plant`, `flowering-plant`, `acorn`, `cattails`, `lily-pad`, `watering-can`, `food-truck`, `barn`, `beehive`, `birdhouse`, `frog-eggs`, `tadpole`, `tadpole-back-legs`, `froglet`, `frog`, `butterfly-eggs`, `chrysalis`, and the eight Moon phases
(`moon-new` to `moon-waning-crescent`), as seen from the Northern Hemisphere.

There are no flags, brands or weapons in the library.

### License and credit

OpenMoji 16.0.0 and our drawings: CC BY-SA 4.0 (`src/weekdoc/art/NOTICE.md`). A packet that prints
any of them carries one credit line at the foot of its last sheet, and so does its teacher guide.
Pictures: [OpenMoji](https://openmoji.org), CC BY-SA 4.0, changed: cleaned and simplified.

### Commands

| Command | Does |
|---|---|
| `venv/bin/python -I scripts/build_art_library.py <downloads>` | Cleans downloaded OpenMoji files into the library: an allowlist of shapes and attributes; anything else stops it |
| `venv/bin/python scripts/draw_art.py` | Draws the entries without a `code` |

### Names the library lacks

| The name a week gives | What prints |
|---|---|
| An id | That drawing |
| Another name, search word, plural or near spelling ("robin", "Frogs") | The closest drawing, with a warning on the run record |
| The same, on a page where the closest drawing is already used | The word on a card, with a warning |
| Nothing close | The word on a card; no picture at all beside a title, a passage or an item with words. With a warning |

## Page heads

`Worksheet.picture` is one id, printed in color beside the page's title. A page without one uses
`WeekDoc.picture`, the week's topic; a week without either prints the head with no picture.
A head without a picture is as tall as the bar and title that weeks had before December 2026.

## Picture pages

Each kind takes data and ids only. Code places everything, the same way every time, and
computes the answers marked below; they replace whatever the author wrote for those items and
print in the teacher guide under "Answers for the picture pages".

| Kind | Data | Answers from code | Answers from the author |
|---|---|---|---|
| `sceneCountWorksheet` | `place`; 2 to 5 `things` with `count` (1 to 9 each, 28 in all); up to 4 pictures in `also`; 1 to 3 `questions` | `things.N`; questions that ask `most`, `fewest`, `how_many_more`, `how_many_in_all`, wording included | `own` questions |
| `pictureStagesWorksheet` | `shape` (`cycle` or `line`); 3 to 6 `stages`; up to 3 `questions` | `stages.N`; the word box | `questions.N` |
| `picturePracticeWorksheet` | 1 to 3 `parts`: `count`, `link`, `pairs`, `trace` | `parts.N.groups.N`, `parts.N.around`, `parts.N.pairs.N`; the mixed order | none |
| `moonPhasesWorksheet` | `moons` (4 or 8); up to 2 `questions` | `moons.N`: the phase and which part to shade; the word box | `questions.N` |

`place` is one of `pond`, `garden`, `forest`, `farm`, `sea`, `sky`, `snow`, `space`, `table`.

The Moon page: the Sun is on the right, so the right half of every Moon on the orbit is lit. A is
new Moon, between Earth and the Sun. The letters run counterclockwise, as seen from above the North
Pole. The Moons to shade are as seen from the Northern Hemisphere.

## Pictures on other kinds

| Kind | Fields |
|---|---|
| `matchingWorksheet` | `left_pictures`, `right_pictures`: one id per item, `""` for none |
| `wordSortWorksheet` | `tile_pictures`: one id per tile, `""` for none |
| `sequencingWorksheet` | `picture` on a step |
| `pictureSequenceWorksheet` | `picture` on a step, instead of `emoji` |
| `pictographWorksheet` | `picture` for every row, or on a row |
| `readingWorksheet` | `picture`: an outline to color beside the passage |

## Checks

| Check | On failure |
|---|---|
| Two of the same or too-alike pictures where the child must tell them apart | Back to the author |
| An eight-Moon page with more than 2 answer lines | Back to the author |
| A name the library lacks | Warning |
| No page that works with pictures on some day (kindergarten to grade 2), or on fewer than 3 days (grades 3 to 5) | Warning |

The fact audit reads each picture as its name and note, and each picture page as a description of
what code draws.
