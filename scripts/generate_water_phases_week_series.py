"""
Phases of Water — Week Series
Grade K | Science + Vocabulary + Writing | Causal Arc: Water has three phases (solid, liquid,
gas) → Heat melts ice (solid → liquid) → More heat evaporates and boils water (liquid → gas)
→ Cold condenses and freezes water (gas → liquid → solid) → Water's round trip: heat and cold
change the phase, but water is always water.

An easy, low-prep kindergarten week. Every day has three short pages:
  1. A read-aloud passage with a simple kitchen experiment in the instructions, three questions
     answered with a sentence frame, and an oral LET'S DISCUSS closer.
  2. A vocabulary page (word sort, sequencing, matching, fill-in-the-blank, feature matrix).
  3. A writing page aimed at 3–4 word sentences (draw/trace/write cells, sentence frames, or
     cause → effect).
Roughly 45–60 minutes per day including the experiment.

Narrator: Pip the Penguin, introduced on Monday. Pip comes from a land of ice and visits the
kitchen to find out what ice really is.

Output (water_phases_week_series/):
  water_phases_week.html                — student packet (16 pages)
  water_phases_week_teacher_guide.html  — supplies, safety, answer keys, discussion guidance,
                                          misconceptions, and extensions

Standards (Virginia SOL, verified against curriculum.db):
  Monday    — VA.SCIENCE.K.k.4.c, VA.SCIENCE.K.k.1, VA.ENGLISH.K.k.rv.1.a, VA.ENGLISH.K.k.rv.1.c
              (water occurs in different phases; classify objects by a single property; discuss
              word meanings; use content-area vocabulary)
  Tuesday   — VA.SCIENCE.K.k.4.c, VA.SCIENCE.K.k.10.c, VA.SCIENCE.K.k.1,
              VA.ENGLISH.K.k.w.2.a, VA.ENGLISH.K.k.ffw.1.e
              (melting; changes can be observed and measured; make predictions; compose simple
              subject + verb sentences; spaces between words)
  Wednesday — VA.SCIENCE.K.k.4.c, VA.SCIENCE.K.k.10.d, VA.ENGLISH.K.k.rv.1.f,
              VA.ENGLISH.K.k.ffw.1.c
              (evaporation and boiling; changes may be fast or slow; use new words; write left to
              right)
  Thursday  — VA.SCIENCE.K.k.4.c, VA.SCIENCE.K.k.10.c, VA.ENGLISH.K.k.rv.1.c,
              VA.ENGLISH.K.k.w.1.c
              (condensation and freezing; observe change; content vocabulary; write in response
              to texts heard)
  Friday    — VA.SCIENCE.K.k.4.c, VA.SCIENCE.K.k.10.c, VA.SCIENCE.K.k.10.d,
              VA.ENGLISH.K.k.w.1.b, VA.ENGLISH.K.k.ffr.1.f, VA.ENGLISH.K.k.dsr.1.d
              (capstone: the whole loop of phase changes; descriptive writing on a topic;
              sentence features — capital letter, end mark; build vocabulary across related
              texts)
"""

import os

os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath("src"))

from print_fonts import font_face_css, font_stack
from worksheet_html_renderer import build_print_packet_html, render_worksheet_html

SENTENCE_TIPS = (
    "Sentence tips: start with a capital letter, leave a finger space between words, "
    "and end with a period."
)


def generate_water_phases_week_series():
    output_dir = Path("water_phases_week_series")
    output_dir.mkdir(exist_ok=True)

    pages: list[tuple[str, str]] = []  # (day_label, html_fragment)

    def add(kind: str, data: dict, day_label: str) -> None:
        fragment = render_worksheet_html(kind, data, day_label)
        if fragment is None:
            raise ValueError(f"No HTML renderer for kind={kind!r}")
        pages.append((day_label, fragment))

    # =========================================================================
    # MONDAY — Water Has Three Phases
    # =========================================================================

    add(
        "readingWorksheet",
        {
            "title": "Monday: Water Has Three Phases",
            "passage_title": "Meet Pip the Penguin!",
            "instructions": (
                "Kitchen experiment — the Three Phases Tray (before reading): Put an ice cube on "
                "a plate and some cold water in a clear cup. A grown-up sets out a mug of very hot "
                "tap water. Touch the ice. Touch the cold water. Watch the hot mug from your seat "
                "— do you see wisps rising? Then listen as a grown-up reads about Pip."
            ),
            "passage": (
                "Meet Pip the Penguin! Pip lives far away, where the land is covered in ice. One "
                'day Pip waddles into your kitchen. "Brr! I love ice," says Pip. "But what is '
                'ice, really?"\n\n'
                "Ice is water! Water can be in three phases. A phase is a way that water can be.\n\n"
                "Ice is a solid. A solid is hard. It keeps its own shape. You can hold an ice cube "
                "in your hand.\n\n"
                "Water in a cup is a liquid. A liquid is wet. It pours and flows. It takes the "
                "shape of its cup.\n\n"
                "Water can be a gas, too! A gas floats up into the air. Water as a gas is called "
                "water vapor. Most of the time we cannot see it. When water is very hot, we can see "
                "steam rise up in a puff.\n\n"
                '"Solid, liquid, gas," Pip sings. "It is all water!"'
            ),
            "vocabulary": [
                {"term": "liquid", "definition": "Wet. It pours and takes the shape of its cup."},
                {"term": "phase", "definition": "A way water can be: solid, liquid, or gas."},
                {"term": "gas", "definition": "It floats up into the air. Often you can't see it."},
                {"term": "steam", "definition": "Very hot water rising up from a pot or mug."},
                {"term": "solid", "definition": "Hard. It keeps its own shape."},
                {"term": "water", "definition": "It can be ice, a drink, or steam."},
            ],
            "questions": [
                {"prompt": "Finish the sentence: Ice is a ______.", "response_lines": 1},
                {"prompt": "What can liquid water do? Water can ______.", "response_lines": 1},
                {"prompt": "Where does steam go? Steam goes ______.", "response_lines": 1},
                {
                    "prompt": (
                        "LET'S DISCUSS: Pip finds a snowman. Is a snowman made of water? "
                        "Which phase is it — solid, liquid, or gas?"
                    ),
                    "response_lines": 0,
                },
            ],
        },
        "Monday",
    )

    add(
        "wordSortWorksheet",
        {
            "title": "Monday: Solid, Liquid, or Gas? — Word Sort",
            "instructions": (
                "A grown-up reads each word. Is it water as a solid, a liquid, or a gas? "
                "Write it (or draw it) in the right box."
            ),
            "categories": [{"label": "Solid"}, {"label": "Liquid"}, {"label": "Gas"}],
            "tiles": [
                "puddle",
                "icicle",
                "steam",
                "ice cube",
                "rain",
                "snowflake",
                "bath water",
                "water vapor",
                "frozen pond",
                "a cup of water",
            ],
        },
        "Monday",
    )

    add(
        "handwritingWorksheet",
        {
            "title": "Monday: My Water Words",
            "instructions": (
                "Draw a picture of the word in the box. Trace the word. "
                "Then write it by yourself on the line."
            ),
            "items": [
                {"text": "solid", "sub_label": "Draw: an ice cube"},
                {"text": "liquid", "sub_label": "Draw: a cup of water"},
                {"text": "gas", "sub_label": "Draw: steam from a mug"},
                {"text": "water", "sub_label": "Draw: Pip the Penguin"},
            ],
            "rows": 2,
            "cols": 2,
        },
        "Monday",
    )

    # =========================================================================
    # TUESDAY — Heat Melts Ice
    # =========================================================================

    add(
        "readingWorksheet",
        {
            "title": "Tuesday: Heat Melts Ice",
            "passage_title": "Pip's Ice Cube Race",
            "instructions": (
                "Kitchen experiment — the Ice Cube Race: Set up three ice cubes. Put one on a "
                "plate on the counter. Put one in a zip-top bag and hold it in your warm hands. "
                "Put one in a bowl of warm tap water. Point to the one you think will melt first "
                "— that is your prediction! Read with Pip while you wait, and check every five "
                "minutes."
            ),
            "passage": (
                "Pip is holding an ice cube. Drip, drip, drip! The ice cube is getting smaller. "
                '"Where is my ice going?" asks Pip.\n\n'
                "The ice is melting. To melt means to change from a solid into a liquid. Heat "
                "makes ice melt. Heat is warmth. It can come from the sun, from a stove, and even "
                "from your own hands!\n\n"
                "When ice gets warm, it cannot stay hard. It turns into wet, runny water. More "
                "heat makes ice melt faster. Ice on a plate melts slowly. Ice in warm water melts "
                "fast!\n\n"
                "Melting is a change we can watch. Pip lines up the ice cube next to a crayon. "
                "The ice gets shorter and shorter. At the end, there is only a puddle.\n\n"
                '"My ice is not gone," says Pip. "It is water now!"'
            ),
            "vocabulary": [
                {"term": "predict", "definition": "To make a smart guess before you test it."},
                {"term": "melt", "definition": "To change from a solid into a liquid."},
                {"term": "puddle", "definition": "A little pool of liquid water."},
                {"term": "heat", "definition": "Warmth. Heat makes ice melt."},
                {"term": "change", "definition": "When something becomes different."},
                {"term": "warm", "definition": "A little bit hot."},
            ],
            "questions": [
                {"prompt": "Finish the sentence: Heat makes ice ______.", "response_lines": 1},
                {
                    "prompt": "Which ice cube melted first in your race? The ______ one.",
                    "response_lines": 1,
                },
                {"prompt": "What is left when ice melts? It is ______.", "response_lines": 1},
                {
                    "prompt": (
                        "LET'S DISCUSS: Pip wants to keep a snowball all summer long. "
                        "Where could Pip keep it? Why would that work?"
                    ),
                    "response_lines": 0,
                },
            ],
        },
        "Tuesday",
    )

    add(
        "sequencingWorksheet",
        {
            "title": "Tuesday: How Ice Melts — Put It in Order",
            "activity_name": "Pip's Melting Ice Cube",
            "instructions": (
                "A grown-up reads each card. Write 1, 2, 3, 4 in the boxes to show what happens "
                "first, next, then, and last. (Or cut the cards out and glue them in order.)"
            ),
            "steps": [
                {"text": "A little puddle sits on the plate.", "correct_order": 4},
                {"text": "Take a hard ice cube out of the freezer.", "correct_order": 1},
                {"text": "The ice cube gets small and wet.", "correct_order": 3},
                {"text": "Put the ice cube on a warm plate.", "correct_order": 2},
            ],
        },
        "Tuesday",
    )

    add(
        "writingScaffoldWorksheet",
        {
            "title": "Tuesday: I Can Write About Melting",
            "topic": "Pip's Ice Cube Race",
            "instructions": "Finish each sentence. Then write one of your own. " + SENTENCE_TIPS,
            "sections": [
                {"label": "1. Finish it", "starter": "Ice can ______.", "lines": 1},
                {"label": "2. Finish it", "starter": "Heat makes ice ______.", "lines": 1},
                {"label": "3. Finish it", "starter": "My ice was ______.", "lines": 1},
                {
                    "label": "4. Your turn! Write 3 or 4 words about your ice race.",
                    "starter": "Example: The ice melted fast.",
                    "lines": 2,
                },
            ],
        },
        "Tuesday",
    )

    # =========================================================================
    # WEDNESDAY — Heat Makes Water Evaporate and Boil
    # =========================================================================

    add(
        "readingWorksheet",
        {
            "title": "Wednesday: Water Goes Up Into the Air",
            "passage_title": "Pip's Disappearing Fish",
            "instructions": (
                "Kitchen experiment — Disappearing Paint: Dip a clean paintbrush in water and "
                "paint a picture on a brown paper bag, a chalkboard, or the sidewalk. Watch it "
                "slowly disappear! Then, grown-up only: heat water in a pot or kettle until it "
                "boils. Sit at the table, a safe distance away, and watch the bubbles and steam."
            ),
            "passage": (
                'Pip paints a fish with water on a paper bag. "Look at my fish!" says Pip. But '
                'soon the fish fades away. "Where did it go?" asks Pip.\n\n'
                "The water went up into the air! It turned into a gas called water vapor. When "
                "liquid water turns into a gas, we say it evaporates. Evaporate means water goes "
                "up into the air.\n\n"
                "Evaporating can be slow. A big puddle takes a long time to dry up. Heat makes "
                "water evaporate faster. A puddle in the sun dries faster than a puddle in the "
                "shade.\n\n"
                "A grown-up heats water on the stove. It gets very, very hot. Big bubbles pop up. "
                "The water boils! Boiling water turns into gas very fast. Steam rises from the "
                "pot.\n\n"
                'Steam is very hot. Only grown-ups work near steam. "I will watch from my chair," '
                "says Pip."
            ),
            "vocabulary": [
                {"term": "boil", "definition": "Water so hot it makes big bubbles."},
                {"term": "dry", "definition": "No water is left."},
                {"term": "evaporate", "definition": "When liquid water goes up into the air."},
                {"term": "water vapor", "definition": "Water as a gas. It is in the air."},
                {"term": "bubbles", "definition": "Round pockets that pop up in boiling water."},
                {"term": "steam", "definition": "Very hot water rising up from a pot."},
            ],
            "questions": [
                {
                    "prompt": "Where did Pip's water fish go? It went ______.",
                    "response_lines": 1,
                },
                {"prompt": "Boiling water has big ______.", "response_lines": 1},
                {"prompt": "Who works near steam? Only ______.", "response_lines": 1},
                {
                    "prompt": (
                        "LET'S DISCUSS: Wet clothes hang outside on a sunny day. The next morning "
                        "they are dry. Where did the water go? Would they dry faster in the sun "
                        "or in the shade?"
                    ),
                    "response_lines": 0,
                },
            ],
        },
        "Wednesday",
    )

    add(
        "matchingWorksheet",
        {
            "title": "Wednesday: Word Match",
            "instructions": (
                "A grown-up reads each word and meaning. Draw a line from the word to what it "
                "means."
            ),
            "left_items": ["evaporate", "boil", "steam", "bubbles", "dry", "gas"],
            "right_items": [
                "water so hot it bubbles",
                "no water left",
                "floats in the air; hard to see",
                "water goes up into the air",
                "round pockets that pop up",
                "hot water rising from a pot",
            ],
        },
        "Wednesday",
    )

    add(
        "handwritingWorksheet",
        {
            "title": "Wednesday: Draw, Trace, Write",
            "instructions": (
                "Read each short sentence with a grown-up. Draw it in the box. Trace the "
                "sentence. Then write it by yourself, with a space between each word."
            ),
            "items": [
                {"text": "Water goes up.", "sub_label": "3 words"},
                {"text": "Steam is hot.", "sub_label": "3 words"},
                {"text": "My fish dried.", "sub_label": "3 words"},
                {"text": "The pot boils.", "sub_label": "3 words"},
            ],
            "rows": 2,
            "cols": 2,
        },
        "Wednesday",
    )

    # =========================================================================
    # THURSDAY — Cold Makes Water Condense and Freeze
    # =========================================================================

    add(
        "readingWorksheet",
        {
            "title": "Thursday: Cold Changes Water Back",
            "passage_title": "Pip's Sweaty Glass",
            "instructions": (
                "Kitchen experiment — the Sweaty Glass and the Freezer Test: First thing, pour "
                "water into an ice cube tray or a small cup and put it in the freezer. Next, fill "
                "a dry glass with ice and cold water. Wait ten minutes, then run a finger down "
                "the outside of the glass. Is it wet? After lunch, check the freezer."
            ),
            "passage": (
                "Pip fills a glass with ice water. Soon tiny drops cover the outside of the glass! "
                '"Is my glass leaking?" asks Pip.\n\n'
                "No! The water came from the air. Air has water vapor in it that we cannot see. "
                "When the vapor touches the cold glass, it cools down. It turns back into tiny "
                "drops of liquid. This is called condensation. Cold turns gas back into liquid.\n\n"
                "Next, Pip puts a tray of water in the freezer. The freezer is very cold. After a "
                "few hours, the water is hard. It is a solid! The water froze. To freeze means to "
                "change from a liquid into a solid. Cold makes water freeze.\n\n"
                '"Heat makes water melt and evaporate," says Pip. "Cold makes water condense and '
                'freeze. Water can change back!"'
            ),
            "vocabulary": [
                {"term": "frozen", "definition": "Turned hard and solid from the cold."},
                {"term": "condensation", "definition": "Water vapor turning back into drops."},
                {"term": "cold", "definition": "Not warm at all. Cold makes water freeze."},
                {"term": "freezer", "definition": "A very cold box in the kitchen."},
                {"term": "freeze", "definition": "To change from a liquid into a solid."},
                {"term": "drops", "definition": "Tiny bits of liquid water."},
            ],
            "questions": [
                {
                    "prompt": "Where did the drops on the glass come from? The ______.",
                    "response_lines": 1,
                },
                {"prompt": "Finish the sentence: Cold makes water ______.", "response_lines": 1},
                {
                    "prompt": "Was your tray frozen after lunch? It was ______.",
                    "response_lines": 1,
                },
                {
                    "prompt": (
                        "LET'S DISCUSS: Pip breathes on a cold window, and it gets foggy. "
                        "Where did the fog come from? Is that like the sweaty glass?"
                    ),
                    "response_lines": 0,
                },
            ],
        },
        "Thursday",
    )

    add(
        "fillInBlankWorksheet",
        {
            "title": "Thursday: Pip's Cold Day — Fill in the Words",
            "instructions": (
                "A grown-up reads the story. Pick a word from the word bank for each blank. "
                "Each word is used one time."
            ),
            "segments": [
                {"text": "Pip put water in the "},
                {"gap": 1},
                {"text": ". It got very "},
                {"gap": 2},
                {"text": ". Now the water is hard. It is "},
                {"gap": 3},
                {"text": "!"},
                {"newline": True},
                {"text": "Then Pip filled a glass with ice. Little "},
                {"gap": 4},
                {"text": " of water formed on the outside. That is called "},
                {"gap": 5},
                {"text": "."},
            ],
            "word_bank": ["freezer", "cold", "frozen", "drops", "condensation"],
            "answers": {
                "1": "freezer",
                "2": "cold",
                "3": "frozen",
                "4": "drops",
                "5": "condensation",
            },
        },
        "Thursday",
    )

    add(
        "causeEffectWorksheet",
        {
            "title": "Thursday: What Happens Next?",
            "instructions": (
                "Read each cause with a grown-up. What happens to the water? Write 3 or 4 words "
                "for each effect. Example: It turns to ice. " + SENTENCE_TIPS
            ),
            "pairs": [
                {"cause": "Put a cup of water in the freezer.", "effect_lines": 1},
                {"cause": "Hold an ice cube in your warm hand.", "effect_lines": 1},
                {"cause": "A grown-up heats water on the stove.", "effect_lines": 1},
                {"cause": "Fill a glass with ice water and wait.", "effect_lines": 1},
            ],
        },
        "Thursday",
    )

    # =========================================================================
    # FRIDAY — Water's Round Trip (Capstone)
    # =========================================================================

    add(
        "readingWorksheet",
        {
            "title": "Friday: Water's Round Trip",
            "passage_title": "Solid, Liquid, Gas — and Back Again!",
            "instructions": (
                "Kitchen experiment — Water's Round Trip (start in the morning): Put two ice "
                "cubes in a zip-top bag, seal it, and tape it to a sunny window. Check it at "
                "snack time and after lunch. Look for melting and for tiny drops on the top of "
                "the bag. At the end of the day, put the bag in the freezer. Check it tomorrow!"
            ),
            "passage": (
                '"I can take water on a round trip!" says Pip.\n\n'
                "Pip starts with an ice cube. Ice is a solid. Pip puts it in a bag by the sunny "
                "window. Heat from the sun melts the ice. Now it is a liquid.\n\n"
                "The sun keeps warming the water. A little bit evaporates into a gas. When that "
                "gas touches the cooler top of the bag, it turns back into tiny drops. That is "
                "condensation!\n\n"
                "At the end of the day, Pip puts the bag in the freezer. Cold freezes the water. "
                "It is ice again!\n\n"
                '"Solid, liquid, gas, and back again," Pip cheers. "Heat and cold change the '
                'phase. But it was water the whole time!"'
            ),
            "vocabulary": [
                {"term": "condensation", "definition": "Water vapor turning back into drops."},
                {"term": "freeze", "definition": "Liquid to solid. Cold does it."},
                {"term": "phase", "definition": "A way water can be: solid, liquid, or gas."},
                {"term": "evaporate", "definition": "Liquid to gas. Water goes into the air."},
                {"term": "melt", "definition": "Solid to liquid. Heat does it."},
            ],
            "questions": [
                {"prompt": "What melted Pip's ice? The ______.", "response_lines": 1},
                {"prompt": "What phase is ice? Ice is a ______.", "response_lines": 1},
                {"prompt": "What did the freezer do? It ______.", "response_lines": 1},
                {
                    "prompt": (
                        "LET'S DISCUSS: A snowflake, a raindrop, and a puff of steam. "
                        "Are they all the same stuff? How do you know?"
                    ),
                    "response_lines": 0,
                },
            ],
        },
        "Friday",
    )

    add(
        "featureMatrixWorksheet",
        {
            "title": "Friday: Ice, Water, and Steam",
            "instructions": (
                "A grown-up reads each word at the top. Put a check in the box if it is true "
                "for that kind of water."
            ),
            "items": ["Ice", "Water", "Steam"],
            "properties": [
                "Is hard",
                "Pours",
                "Floats up",
                "Keeps its shape",
                "Can melt",
                "Can freeze",
            ],
        },
        "Friday",
    )

    add(
        "writingScaffoldWorksheet",
        {
            "title": "Friday: My Water Book",
            "topic": "Water has three phases",
            "instructions": (
                "Write one sentence for each page of your Water Book. Use 3 or 4 words. "
                + SENTENCE_TIPS
            ),
            "sections": [
                {"label": "Page 1 — Solid", "starter": "Ice is ______.", "lines": 1},
                {"label": "Page 2 — Liquid", "starter": "Water can ______.", "lines": 1},
                {"label": "Page 3 — Gas", "starter": "Steam goes ______.", "lines": 1},
                {
                    "label": "Page 4 — My favorite thing I learned",
                    "starter": "Write 3 or 4 words of your own.",
                    "lines": 2,
                },
            ],
        },
        "Friday",
    )

    # =========================================================================
    # PARENT FEEDBACK & TEACHING NOTES
    # =========================================================================

    add(
        "readingWorksheet",
        {
            "title": "Parent Feedback & Teaching Notes",
            "passage_title": "How Did Water Week Go?",
            "instructions": (
                "For the grown-up: fill this in at the end of the week. It helps plan "
                "what to review and what to teach next."
            ),
            "passage": (
                "This week your kindergartners met Pip the Penguin and learned that water has "
                "three phases: solid (ice), liquid (water), and gas (water vapor and steam). They "
                "saw that heat makes ice melt and water evaporate or boil, and that cold makes "
                "water condense and freeze. Every day they used new science words and wrote short "
                "3–4 word sentences."
            ),
            "vocabulary": [
                {"term": "Words to check", "definition": "solid, liquid, gas, phase, steam"},
                {"term": "Change words", "definition": "melt, evaporate, boil, condense, freeze"},
                {"term": "Writing goal", "definition": "3–4 words, capital, spaces, period"},
            ],
            "questions": [
                {
                    "prompt": (
                        "Which water words can your child say AND use correctly in a sentence?"
                    ),
                    "response_lines": 2,
                },
                {
                    "prompt": (
                        "Can your child tell you what heat does to ice, and what cold does to "
                        "water? (Circle: yes / with help / not yet)"
                    ),
                    "response_lines": 1,
                },
                {
                    "prompt": (
                        "Writing: did your child write 3–4 word sentences with spaces between "
                        "words? What needs more practice?"
                    ),
                    "response_lines": 2,
                },
                {
                    "prompt": "Which kitchen experiment sparked the most questions or excitement?",
                    "response_lines": 2,
                },
                {"prompt": "Topics or words to revisit next week:", "response_lines": 2},
            ],
        },
        "Friday",
    )

    # =========================================================================
    # Assemble & write
    # =========================================================================

    html = build_print_packet_html(pages, packet_title="Water Week — Solid, Liquid, Gas with Pip")
    out_path = output_dir / "water_phases_week.html"
    out_path.write_text(html, encoding="utf-8")

    TEACHER_GUIDE = (
        """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Water Week — Teacher / Parent Guide</title>
  <style>
"""
        + font_face_css("adult")
        + """    @page { size: letter; margin: 0.5in 0.6in; }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: """
        + font_stack("adult")
        + """; font-size: 11pt; color: #1B2433; line-height: 1.55; }
    @media screen { body { background: #b0b0b0; padding: 24px; } .page { background: white; max-width: 7.5in; margin: 0 auto 28px; padding: 0.45in 0.5in; box-shadow: 0 4px 18px rgba(0,0,0,.28); min-height: 10.3in; } }
    @media print { body { background: white; padding: 0; } .page { padding: 0; box-shadow: none; } * { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }
    .page { page-break-after: always; break-after: page; }
    .page:last-child { page-break-after: avoid; break-after: avoid; }
    h1 { font-size: 18pt; color: #1d4ed8; border-bottom: 3px solid #1d4ed8; padding-bottom: 5px; margin-bottom: 12px; }
    h2 { font-size: 13pt; color: #fff; background: #1d4ed8; padding: 5px 10px; border-radius: 3px; margin: 14px 0 6px; }
    h2.tue { background: #15803d; }
    h2.wed { background: #7c3aed; }
    h2.thu { background: #c2410c; }
    h2.fri { background: #0f766e; }
    h2.gen { background: #334155; }
    h3 { font-size: 10.5pt; font-weight: bold; color: #444; margin: 8px 0 3px; text-transform: uppercase; letter-spacing: 0.04em; }
    p, li { font-size: 10pt; margin-bottom: 5px; }
    ul, ol { padding-left: 18px; margin-bottom: 8px; }
    .answer-box { background: #f0f4ff; border-left: 4px solid #1d4ed8; padding: 6px 10px; margin: 4px 0 10px; border-radius: 0 4px 4px 0; font-size: 10pt; }
    .answer-box.tue { background: #f0fff4; border-color: #15803d; }
    .answer-box.wed { background: #f5f0ff; border-color: #7c3aed; }
    .answer-box.thu { background: #fff7f0; border-color: #c2410c; }
    .answer-box.fri { background: #f0fff8; border-color: #0f766e; }
    .misconception { background: #fff3cd; border-left: 4px solid #d97706; padding: 6px 10px; margin: 4px 0 8px; border-radius: 0 4px 4px 0; font-size: 10pt; }
    .extension { background: #e8f5e9; border-left: 4px solid #15803d; padding: 6px 10px; margin: 4px 0 8px; border-radius: 0 4px 4px 0; font-size: 10pt; }
    .discuss { background: #fce7f3; border-left: 4px solid #9d174d; padding: 6px 10px; margin: 4px 0 8px; border-radius: 0 4px 4px 0; font-size: 10pt; }
    .safety { background: #fee2e2; border-left: 4px solid #b91c1c; padding: 6px 10px; margin: 4px 0 8px; border-radius: 0 4px 4px 0; font-size: 10pt; }
    table.fm { border-collapse: collapse; font-size: 10pt; margin: 4px 0 8px; }
    table.fm th, table.fm td { border: 1px solid #999; padding: 3px 8px; text-align: center; }
  </style>
</head>
<body>

<div class="page">
  <h1>Water Week — Teacher / Parent Guide</h1>
  <p><strong>Theme:</strong> Phases of water &nbsp;|&nbsp; <strong>Audience:</strong> Kindergarten
  &nbsp;|&nbsp; <strong>Narrator:</strong> Pip the Penguin</p>
  <p><strong>Causal Arc:</strong> Water has three phases &rarr; Heat melts ice &rarr; Heat
  evaporates and boils water &rarr; Cold condenses and freezes water &rarr; Water's round trip</p>
  <p><strong>Daily rhythm (about 45–60 minutes):</strong> do the kitchen experiment (10–15 min),
  read the passage aloud and talk through the questions (10 min), the vocabulary page (10 min),
  the writing page (10 min). Children answer the reading questions by finishing the sentence
  frame — a word or two is enough. Read every page aloud; the children are not expected to read
  the passages on their own.</p>

  <h2 class="gen">Supply List (all week)</h2>
  <ul>
    <li>Ice cubes (lots) and an ice cube tray or small cups</li>
    <li>Plates, a bowl, clear cups, and one clear drinking glass</li>
    <li>Zip-top sandwich bags and tape</li>
    <li>A clean paintbrush and a brown paper bag (or chalkboard or sidewalk)</li>
    <li>A mug, plus a kettle or pot and stove for the grown-up</li>
    <li>Crayons, pencils, scissors and glue (optional, for Tuesday's cards)</li>
  </ul>
  <h3>Safety</h3>
  <div class="safety">
    <p>Hot water, boiling water, and steam are <strong>grown-up only</strong> (Monday's mug and
    Wednesday's pot). Steam burns faster than hot water. Seat children at the table, an arm's
    length plus away from the stove, and keep pot handles turned inward. Holding ice for a long
    time can hurt small hands — use the zip-top bag on Tuesday and swap hands often.</p>
  </div>
  <h3>The Science in One Paragraph (for grown-ups)</h3>
  <p>Water is the same substance whether it is ice, liquid, or vapor; only the arrangement and
  movement of its particles change. Adding heat turns solid to liquid (melting) and liquid to gas
  (evaporation; boiling is fast evaporation throughout the liquid). Removing heat reverses it: gas
  to liquid (condensation) and liquid to solid (freezing). Water vapor itself is invisible. The
  white "steam" you see over a pot is actually tiny liquid droplets that have already condensed
  in cooler air. The clear gap right above a kettle spout is the true gas. At kindergarten level it
  is fine to call the visible puff "steam" and say it is water going up into the air, as the
  packet does.</p>

  <h2>Monday — Water Has Three Phases</h2>
  <h3>Answer Key — Reading Questions</h3>
  <div class="answer-box">
    <p><strong>Q1:</strong> Ice is a <em>solid</em>.</p>
    <p><strong>Q2:</strong> Water can <em>pour / flow / splash</em> (accept any liquid action).</p>
    <p><strong>Q3:</strong> Steam goes <em>up / into the air</em>.</p>
  </div>
  <h3>LET'S DISCUSS Guidance</h3>
  <div class="discuss">
    <p><em>"Is a snowman made of water? Which phase?"</em> Yes — snow is frozen water, so a
    snowman is water as a solid. Push further: "What happens to the snowman on a sunny day?" (It
    melts into a liquid — a preview of Tuesday.)</p>
  </div>
  <h3>Word Sort Answer Key</h3>
  <div class="answer-box">
    <p><strong>Solid:</strong> icicle, ice cube, snowflake, frozen pond</p>
    <p><strong>Liquid:</strong> puddle, rain, bath water, a cup of water</p>
    <p><strong>Gas:</strong> steam, water vapor</p>
    <p><em>Children who are not yet writing can draw a quick picture in the box or you can
    write the word while they point.</em></p>
  </div>
  <h3>Handwriting Page</h3>
  <div class="answer-box"><p>Drawings will vary. Check that the child traces from left to right
  and copies the word with letters on the line.</p></div>
  <h3>Misconceptions to Watch</h3>
  <div class="misconception">
    <p>"Ice isn't water, it's ice." Many young children treat ice, water, and steam as three
    different things. The big idea of the whole week is that they are the <em>same stuff</em> in
    different phases. Repeat Pip's line often: "It is all water!"</p>
  </div>
  <h3>Extension Activity</h3>
  <div class="extension">
    <p>Phase hunt: walk through the house and find water in each phase — ice in the freezer,
    liquid in the faucet, and (on a cold day) the "breath cloud" when you exhale outside.</p>
  </div>
</div>

<div class="page">
  <h2 class="tue">Tuesday — Heat Melts Ice</h2>
  <h3>Answer Key — Reading Questions</h3>
  <div class="answer-box tue">
    <p><strong>Q1:</strong> Heat makes ice <em>melt</em>.</p>
    <p><strong>Q2:</strong> Usually <em>the warm water one</em> wins, then the one in warm hands,
    and the plate is slowest. Accept what actually happened — real results beat the expected
    ones.</p>
    <p><strong>Q3:</strong> It is <em>water / a puddle</em>.</p>
  </div>
  <h3>LET'S DISCUSS Guidance</h3>
  <div class="discuss">
    <p><em>"Where could Pip keep a snowball all summer?"</em> In the freezer — it is cold, so
    there is not enough heat to melt the snowball. Praise any answer that names a cold place
    (a cooler, a cave) and says <em>why</em>.</p>
  </div>
  <h3>Sequencing Answer Key</h3>
  <div class="answer-box tue">
    <p>1 — Take a hard ice cube out of the freezer. &nbsp;2 — Put the ice cube on a warm plate.
    &nbsp;3 — The ice cube gets small and wet. &nbsp;4 — A little puddle sits on the plate.</p>
  </div>
  <h3>Writing Page — Sample Answers</h3>
  <div class="answer-box tue">
    <p>Ice can <em>melt</em>. &nbsp;Heat makes ice <em>melt</em>. &nbsp;My ice was <em>cold /
    wet / slippery</em>. &nbsp;Own sentence, e.g. "The ice melted fast." or "My hands got cold."
    Invented spelling is fine (e.g. "melt" as "mlt") — praise the spaces and the period.</p>
  </div>
  <h3>Misconceptions to Watch</h3>
  <div class="misconception">
    <p>"The ice disappeared." Point to the puddle: the ice did not vanish, it changed phase. Mass
    is the same — pour the melt water back into the tray tonight and refreeze it to prove it.</p>
  </div>
  <h3>Extension Activity</h3>
  <div class="extension">
    <p>Frozen treasure: freeze a small toy inside a cup of water overnight. Give the child warm
    water, a spoon, and salt and let them free it. Which tool melts the ice fastest?</p>
  </div>

  <h2 class="wed">Wednesday — Water Goes Up Into the Air</h2>
  <h3>Answer Key — Reading Questions</h3>
  <div class="answer-box wed">
    <p><strong>Q1:</strong> It went <em>into the air / up</em> (it evaporated).</p>
    <p><strong>Q2:</strong> Boiling water has big <em>bubbles</em>.</p>
    <p><strong>Q3:</strong> Only <em>grown-ups</em>.</p>
  </div>
  <h3>LET'S DISCUSS Guidance</h3>
  <div class="discuss">
    <p><em>"Where did the water in the wet clothes go?"</em> It evaporated into the air as water
    vapor. In the sun they dry faster, because heat makes water evaporate faster. Connect it to
    the painted fish: the sunny spot on the sidewalk dries first.</p>
  </div>
  <h3>Matching Answer Key</h3>
  <div class="answer-box wed">
    <p>evaporate &rarr; water goes up into the air &nbsp;|&nbsp; boil &rarr; water so hot it
    bubbles &nbsp;|&nbsp; steam &rarr; hot water rising from a pot &nbsp;|&nbsp; bubbles &rarr;
    round pockets that pop up &nbsp;|&nbsp; dry &rarr; no water left &nbsp;|&nbsp; gas &rarr;
    floats in the air; hard to see</p>
  </div>
  <h3>Draw, Trace, Write</h3>
  <div class="answer-box wed"><p>Look for finger spaces between the three words and a period at
  the end. Children who tire can trace only and dictate the drawing caption to you.</p></div>
  <h3>Misconceptions to Watch</h3>
  <div class="misconception">
    <p>"The paper soaked it up." Some water does soak in, but a chalkboard or sidewalk can't
    absorb it and the picture still disappears — so it must have gone into the air. Also, the
    bubbles in boiling water are water vapor, not air.</p>
  </div>
  <h3>Extension Activity</h3>
  <div class="extension">
    <p>Puddle race: paint two identical water squares on the sidewalk, one in sun and one in shade.
    Which disappears first? Use a timer and draw the winner.</p>
  </div>
</div>

<div class="page">
  <h2 class="thu">Thursday — Cold Changes Water Back</h2>
  <h3>Answer Key — Reading Questions</h3>
  <div class="answer-box thu">
    <p><strong>Q1:</strong> The <em>air</em> (water vapor in the air condensed on the cold
    glass).</p>
    <p><strong>Q2:</strong> Cold makes water <em>freeze</em>.</p>
    <p><strong>Q3:</strong> It was <em>frozen / hard / ice</em> (a small cup may only be slushy
    after a few hours — "slushy" is a great observation).</p>
  </div>
  <h3>LET'S DISCUSS Guidance</h3>
  <div class="discuss">
    <p><em>"Why does a cold window get foggy when Pip breathes on it?"</em> Your breath has water
    vapor in it. When it touches the cold window it condenses into tiny drops — exactly like the
    sweaty glass. Try it on a cold window or a mirror from the fridge.</p>
  </div>
  <h3>Fill in the Words — Answer Key</h3>
  <div class="answer-box thu">
    <p>(1) freezer &nbsp;(2) cold &nbsp;(3) frozen &nbsp;(4) drops &nbsp;(5) condensation</p>
  </div>
  <h3>Cause &rarr; Effect — Sample Answers</h3>
  <div class="answer-box thu">
    <p>Freezer &rarr; "It turns to ice." / "The water freezes." &nbsp;|&nbsp; Warm hand &rarr;
    "The ice melts." &nbsp;|&nbsp; Stove &rarr; "The water boils." / "Steam goes up."
    &nbsp;|&nbsp; Ice water glass &rarr; "Drops form outside." / "The glass gets wet."</p>
  </div>
  <h3>Misconceptions to Watch</h3>
  <div class="misconception">
    <p>"The water leaked through the glass." Test it: add food coloring to the ice water. The
    drops on the outside stay clear, so they did not come from inside the glass.</p>
  </div>
  <h3>Extension Activity</h3>
  <div class="extension">
    <p>Make juice pops: pour juice into small cups with a spoon handle standing in each and freeze
    them. While eating, name every phase change: freezing in the freezer, melting in your mouth.</p>
  </div>

  <h2 class="fri">Friday — Water's Round Trip (Capstone)</h2>
  <h3>Answer Key — Reading Questions</h3>
  <div class="answer-box fri">
    <p><strong>Q1:</strong> The <em>sun / heat</em>.</p>
    <p><strong>Q2:</strong> Ice is a <em>solid</em>.</p>
    <p><strong>Q3:</strong> It <em>froze the water / made ice</em>.</p>
  </div>
  <h3>LET'S DISCUSS Guidance</h3>
  <div class="discuss">
    <p><em>"Are a snowflake, a raindrop, and a puff of steam the same stuff?"</em> Yes — all
    three are water in different phases. Evidence from the week: ice melted into water (Tue),
    water went up as vapor (Wed), and vapor came back as drops and water froze into ice (Thu).</p>
  </div>
  <h3>Feature Matrix Answer Key</h3>
  <table class="fm">
    <tr><th></th><th>Is hard</th><th>Pours</th><th>Floats up</th><th>Keeps its shape</th><th>Can melt</th><th>Can freeze</th></tr>
    <tr><td>Ice</td><td>&#10003;</td><td></td><td></td><td>&#10003;</td><td>&#10003;</td><td></td></tr>
    <tr><td>Water</td><td></td><td>&#10003;</td><td></td><td></td><td></td><td>&#10003;</td></tr>
    <tr><td>Steam</td><td></td><td></td><td>&#10003;</td><td></td><td></td><td></td></tr>
  </table>
  <p><em>If a child checks "Can freeze" for steam, ask them to explain — steam can condense to
  water and then freeze, so a thoughtful reason deserves credit.</em></p>
  <h3>My Water Book — Sample Answers</h3>
  <div class="answer-box fri">
    <p>Ice is <em>cold / hard / a solid</em>. &nbsp;Water can <em>pour / freeze / splash</em>.
    &nbsp;Steam goes <em>up</em>. &nbsp;Own sentence, e.g. "Cold makes ice." / "Water is
    everywhere." Fold the page into a little book and have the child read it to someone.</p>
  </div>
  <h3>Misconceptions to Watch</h3>
  <div class="misconception">
    <p>"New water appeared in the bag." The drops at the top came from the same water at the
    bottom — it evaporated and condensed. Nothing got in; the bag was sealed.</p>
  </div>
  <h3>Extension Activity</h3>
  <div class="extension">
    <p>Act it out: children huddle close and still (solid ice), then wiggle and slide around each
    other (liquid water), then spread out and zoom around the room (gas). Call out "Heat!" and
    "Cold!" to change their phase.</p>
  </div>
</div>

</body>
</html>"""
    )

    guide_path = output_dir / "water_phases_week_teacher_guide.html"
    guide_path.write_text(TEACHER_GUIDE, encoding="utf-8")

    print(f"Generated {len(pages)} pages -> {output_dir}/")
    print(f"Student packet:  {out_path}")
    print(f"Teacher guide:   {guide_path}")
    labels = [
        "Mon p1 — Reading: Meet Pip — Water Has Three Phases",
        "Mon p2 — Word Sort: Solid, Liquid, or Gas?",
        "Mon p3 — Handwriting: My Water Words",
        "Tue p1 — Reading: Heat Melts Ice (Ice Cube Race)",
        "Tue p2 — Sequencing: How Ice Melts",
        "Tue p3 — Writing: I Can Write About Melting",
        "Wed p1 — Reading: Water Goes Up Into the Air",
        "Wed p2 — Matching: Word Match",
        "Wed p3 — Handwriting: Draw, Trace, Write sentences",
        "Thu p1 — Reading: Cold Changes Water Back",
        "Thu p2 — Fill in the Blank: Pip's Cold Day",
        "Thu p3 — Cause and Effect: What Happens Next?",
        "Fri p1 — Reading: Water's Round Trip (Capstone)",
        "Fri p2 — Feature Matrix: Ice, Water, and Steam",
        "Fri p3 — Writing: My Water Book",
        "       — Parent Feedback & Teaching Notes",
    ]
    for label in labels:
        print(f"    {label}")


if __name__ == "__main__":
    generate_water_phases_week_series()
