# Included weeks and worksheet types

## Weeks

Each week is a tracked script in `scripts/`. Run one with `venv/bin/python scripts/<name>`. Output
goes to `<theme>_week_series/` at the repo root, which git ignores.

| Script | Grade | Subject | Output |
|---|---|---|---|
| `generate_weather_week_series.py` | K–1 | Science | Printable packet and teacher guide |
| `generate_data_week_series.py` | 1–2 | Science, data and graphing | Printable packet and teacher guide |
| `generate_matter_week_series.py` | K–1 | Science | Printable packet and teacher guide |
| `generate_sky_week_series.py` | K–1 | Science | Printable packet and teacher guide |
| `generate_money_week_series.py` | K–1 | Math, social studies | Printable packet and teacher guide |
| `generate_game_theory_week_series.py` | 1–2 | Games, logic, math | Printable packet and teacher guide. Each day is built around a family game |
| `generate_test_taking_strategies_series.py` | K–1 | Study skills | Printable packet and teacher guide. Two days, not five |
| `generate_arithmetic_week_series.py` | K–1 | Math: addition and subtraction strategies | Printable packet and teacher guide |
| `generate_body_junior_week_series.py` | K, pre-reader | Science: the human body | Printable packet and teacher guide |
| `generate_body_week_series.py` | 2–3 | Science: the human body | Printable packet and teacher guide |
| `generate_depot_week_series.py` | 1 | Math: place value. Also prints cargo cutouts | Printable packet and teacher guide |
| `generate_football_week_series.py` | 2–3 | Physics and measurement | Printable packet and teacher guide |
| `generate_fractions_week_series.py` | 2–3 | Math: fractions | Printable packet and teacher guide |
| `generate_geography_week_series.py` | K–1 | Continents, oceans and countries | Printable packet and teacher guide |
| `generate_kitchen_science_week_series.py` | K–1 | Science experiments | Printable packet and teacher guide |
| `generate_number_line_week_series.py` | 1 | Math: number line | Printable packet and teacher guide |
| `generate_sports_reporter_week_series.py` | K–1 | Language arts and math | Printable packet and teacher guide |
| `generate_theodore_geometry_week_series.py` | K | Math: shapes, patterns and logic | Printable packet and teacher guide |
| `generate_theodore_truck_math_week_series.py` | Pre-K | Math: counting | Printable packet and teacher guide |
| `generate_water_phases_week_series.py` | K | Science: phases of water | Printable packet and teacher guide |

The first seven can be read without running anything in [`examples/`](../../examples/).

`generate_phonics_blends_series.py` is not a week. It writes four phonics word lists to
`output/phonics_blends/`.

## Worksheet types

Every type renders as HTML and can go in a printed packet.

| Group | Types |
|---|---|
| Reading and writing | reading comprehension, writing scaffold, story map, letter, handwriting, alphabet tracing, fill-in-the-blank |
| Sorting and comparing | feature matrix, tree map, odd-one-out, matching, word sort, T-chart, Venn diagram, Frayer model |
| Order and cause | sequencing, picture sequence, cause and effect |
| Math | two-operand math, number line, ten frame, read the clock, bar graph, pictograph, shape identification, error audit |
| Visual | labeled diagram, pixel copy, mirror message |

Fields and renderers for each type: [`AGENTS.md` §3](../../AGENTS.md#3-supported-worksheet-types)
and [Worksheet types](worksheet-types.md).
