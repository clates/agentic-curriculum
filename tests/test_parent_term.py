"""Cost projections only use fully priced, completed school weeks."""

import json
import sqlite3

import pytest

from scripts.run_parent_term import report


@pytest.fixture
def term(tmp_path):
    with sqlite3.connect(tmp_path / "term.db") as c:
        c.execute("CREATE TABLE weekly_packets(packet_id)")
        c.execute(
            "CREATE TABLE llm_usage(task,model,status,cost_usd,prompt_tokens,completion_tokens)"
        )
        c.executemany(
            "INSERT INTO llm_usage VALUES ('author','model','ok',?,1,2)",
            [(0.25,), (0.15,), (0.08,)],
        )
    for n in (1, 2):
        state = {
            "plans": [
                {
                    "week_start": str(i),
                    "picked_option": "a",
                    "packet_id": str(i),
                    "status": "printed",
                }
                for i in range(n)
            ],
            "feedback": [
                {"packet_id": str(i), "quick_rating": "smooth", "quantity_feedback": 0}
                for i in range(n)
            ],
            "progress": [{}],
            "usage": [
                {
                    "task": "author",
                    "status": "ok",
                    "calls": n,
                    "priced": n,
                    "usd": 0.25 if n == 1 else 0.40,
                }
            ],
        }
        (tmp_path / f"check{n}.json").write_text(json.dumps(state))
    return tmp_path


def test_partial_run_keeps_failed_week_spend_out_of_projection(term):
    result = report(term, 3, live=True, passed=False)
    assert result["completed"] == 2
    assert result["reported_usd"] == pytest.approx(0.48)
    assert [w["usd"] for w in result["weeks"]] == [0.25, 0.15]
    assert result["projection_usd"]["30_students_13_weeks"] == 78


def test_no_projection_for_fixtures_or_missing_prices(term):
    assert "projection_usd" not in report(term, 2, live=False, passed=True)
    path = term / "check2.json"
    state = json.loads(path.read_text())
    state["usage"][0]["priced"] = 1
    path.write_text(json.dumps(state))
    assert "projection_usd" not in report(term, 2, live=True, passed=True)
