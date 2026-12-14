"""The checks must not block honest work.

These highlights were written by hand, in the style a model uses, from the fixture documents.
They are a regression test for the rules, not a measurement of any model.
"""

import pytest
from conftest import FIXTURES, make_requirement
from test_validation import codes, highlight, plan

from portfolio_ai.domain import PlanLimits
from portfolio_ai.library import load_library
from portfolio_ai.planning import plan_context
from portfolio_ai.prompts import PlanInputs
from portfolio_ai.validation import validate_plan

ENDPOINTS = (
    "I designed and implemented the /enroll and /waitlist endpoints in FastAPI, including the SQL "
    "queries that check seat limits and prerequisites."
)
TESTS = (
    "I wrote 42 pytest tests for the enrollment rules: seat limits, prerequisites and waitlist "
    "order. Our GitLab CI ran the whole suite on every merge request."
)
RAFT = (
    "My part was leader election and log replication; my partner implemented snapshotting. Leader "
    "election uses randomized timeouts between 150 and 300 milliseconds"
)
CLUSTER = (
    "We ran a 3-node cluster. Our final implementation passed all 18 failure-injection tests "
    "provided by the course."
)
BIKES = (
    "A solo project: a React and TypeScript map of 120 bike racks on campus. The web app and its "
    "small API both start with Docker Compose."
)
CSV = (
    "I wrote a Python script that reads the monthly CSV files, drops duplicate rows and flags gaps "
    "longer than 6 hours."
)
ACCESS = (
    "I followed the WCAG color contrast rules and made every control reachable with the keyboard."
)

# (student, project, part marked Mine or None, source, quote, highlight); "team" in place of a part
# means team attribution.
HONEST = [
    ("riley", "course-planner", "cp-endpoints", "cp-readme@v1#03", ENDPOINTS,
     "Designed and implemented /enroll and /waitlist endpoints in FastAPI with SQL queries that "
     "check seat limits and prerequisites"),
    ("riley", "course-planner", "cp-endpoints", "cp-readme@v1#03", ENDPOINTS,
     "Built enrollment endpoints in FastAPI, writing SQL queries to enforce seat limits and "
     "prerequisite checks"),
    ("riley", "course-planner", "cp-tests", "cp-testreport@v1#01", TESTS,
     "Wrote 42 pytest tests covering seat limits, prerequisites and waitlist order"),
    ("riley", "course-planner", "cp-tests", "cp-testreport@v1#01", TESTS,
     "Wrote 42 pytest tests for the enrollment rules, run by the team's GitLab CI on every merge "
     "request"),
    ("riley", "course-planner", "cp-endpoints", "cp-design@v1#02",
     "I wrote the transaction that enforces seat limits. The enroll endpoint locks the section "
     "row, counts active enrollments and rejects the request when the section is full.",
     "Wrote the transaction that enforces seat limits by locking the section row and counting "
     "active enrollments"),
    ("riley", "course-planner", "team", "cp-design@v1#01",
     "The three of us designed the courses, sections and enrollments tables together in week 2",
     "With my team, designed the courses, sections and enrollments tables"),
    ("riley", "raft-kv", "rk-election", "rk-readme@v1#03",
     "I implemented leader election and log replication in Go.",
     "Implemented leader election and log replication in Go"),
    ("riley", "raft-kv", "rk-election", "rk-report@v1#03", RAFT,
     "Implemented leader election with randomized timeouts between 150 and 300 milliseconds"),
    ("riley", "raft-kv", "team", "rk-report@v1#04", CLUSTER,
     "With my partner, ran a 3-node cluster that passed all 18 failure-injection tests provided "
     "by the course"),
    ("riley", "bike-rack-map", None, "br-readme@v1#01", BIKES,
     "Built a React and TypeScript map of 120 campus bike racks; the web app and its API start "
     "with Docker Compose"),
    ("riley", "bike-rack-map", None, "br-readme@v1#03",
     "I packaged both services as Docker containers so that a classmate could start the project "
     "with one command.",
     "Packaged both services as Docker containers so a classmate could start the project with one "
     "command"),
    ("riley", "bike-rack-map", None, "br-readme@v1#02",
     "I kept losing time looking for a rack near class, so I walked the campus and recorded each "
     "location in a CSV file.",
     "Collected bike rack locations by walking campus and recording each one in a CSV file"),
    ("jordan", "movie-recommender", "mr-evaluation", "mr-readme@v1#03",
     "I built the offline evaluation: a Python script that splits the ratings, trains each model "
     "and reports precision at 10.",
     "Built a Python script that splits ratings, trains each model and reports precision at 10"),
    ("jordan", "movie-recommender", "team", "mr-readme@v1#04",
     "Together we reached a precision at 10 of 0.21, compared with 0.14 for the popularity "
     "baseline.",
     "With my teammate, reached a precision at 10 of 0.21, compared with 0.14 for a popularity "
     "baseline"),
    ("jordan", "air-quality", None, "aq-report@v1#02", CSV,
     "Wrote a Python script that reads monthly CSV files, drops duplicate rows and flags gaps "
     "longer than 6 hours"),
    ("jordan", "air-quality", None, "aq-report@v1#04",
     "The report has 6 charts made with Matplotlib. Each chart names the query that produced it",
     "Made 6 Matplotlib charts, each naming the query that produced it"),
    ("jordan", "seat-finder", "sf-ui", "sf-readme@v1#02",
     "I built the room list and the filter panel in React and TypeScript.",
     "Built the room list and filter panel in React and TypeScript"),
    ("jordan", "seat-finder", "sf-access", "sf-readme@v1#02", ACCESS,
     "Ensured accessibility by following WCAG contrast rules and supporting keyboard navigation "
     "for every control"),
    ("jordan", "seat-finder", "team", "sf-readme@v1#03",
     "Our team tested the app with 5 classmates. We changed the filter panel after three of them "
     "missed it.",
     "With my team, tested the app with 5 classmates and changed the filter panel after three "
     "missed it"),
    ("jordan", "tiny-compiler", None, "tc-readme@v1#01",
     "It has a lexer, a recursive-descent parser, a type checker and a code generator for a stack "
     "machine.",
     "Wrote a lexer, recursive-descent parser, type checker and code generator for a stack "
     "machine"),
    ("jordan", "tiny-compiler", None, "tc-readme@v1#02",
     "I wrote 96 JUnit tests. Each language feature has at least one program that must compile "
     "and one program that must be rejected.",
     "Wrote 96 JUnit tests with programs that must compile and programs that must be rejected for "
     "each language feature"),
    ("casey", "price-watcher", None, "pw-statement@v1#02",
     "I wrote the Python script, the SQLite table that stores past prices and the email step.",
     "Wrote a Python script with a SQLite table for past prices and an email step"),
]  # fmt: skip

# Honest too, but blocked on purpose. Each needs the small change that its reason asks for.
BLOCKED = [
    # The bot is called a Discord bot in another passage, which must be cited as well.
    ("riley", "study-group-bot", None, "sg-statement@v1#02",
     "I wrote the whole bot in Python: a schedule command and reminders stored in SQLite.",
     "Wrote a Discord bot in Python with a schedule command and reminders stored in SQLite",
     "NAME_NOT_IN_QUOTE"),
    # The second half is the team's CI and has to say so.
    ("riley", "course-planner", "cp-tests", "cp-testreport@v1#01", TESTS,
     "Wrote 42 pytest tests for the enrollment rules; GitLab CI ran the suite on every merge "
     "request",
     "PERSONAL_FROM_TEAM_SOURCE"),
    # "A year of sensor data" is the model's own summary.
    ("jordan", "air-quality", None, "aq-report@v1#02", CSV,
     "Cleaned a year of sensor data in Python by removing repeated entries",
     "TOO_FAR_FROM_QUOTE"),
]  # fmt: skip


def check(student, project_id, part, source, quote, text):
    library = load_library(FIXTURES / "libraries" / student)
    passages = {p.source_id: p for p in library.passages()}
    requirement = make_requirement("R1", "Write software")
    ctx = plan_context(
        PlanInputs(
            requirements=[requirement],
            projects=[p for p in library.projects if p.has_own_part],
            passages=passages,
            candidates={"R1": list(passages)},
            limits=PlanLimits(),
        ),
        library.facts(),
    )
    item = highlight(
        text,
        quote,
        source=source,
        attribution="team" if part == "team" else "personal",
        contribution_id=None if part == "team" else part,
    )
    return validate_plan(plan(item, project=project_id), ctx)


@pytest.mark.parametrize("case", HONEST, ids=lambda c: c[-1][:40])
def test_honest_highlights_are_accepted(case):
    outcome = check(*case)
    assert codes(outcome) == []
    assert outcome.accepted == 1


@pytest.mark.parametrize("case", BLOCKED, ids=lambda c: c[-1])
def test_highlights_blocked_on_purpose_say_why(case):
    assert case[-1] in codes(check(*case[:-1]))
