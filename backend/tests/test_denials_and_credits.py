"""Work that was given up without a "not", and work credited without a verb.

The quote of each sentence is in [brackets]. Each list of faults has a list of counterexamples: a
rule that rejects honest work is as wrong as one that accepts a false claim. Most of them were
written before the rules, as a blind check (see "Round 4" in docs/evaluation.md).
"""

import pytest
from conftest import make_document, make_project, make_requirement
from test_mr2_regressions import answer, highlight, plan

from portfolio_ai.domain import Contribution, ContributionMark, CoverageStatus
from portfolio_ai.errors import InvalidModelOutputError
from portfolio_ai.textchecks import (
    Quoted,
    borrowed_words,
    credited_people,
    drops_set_aside,
    negation_after,
    says_not_done,
    set_aside,
    usable_for_personal_claim,
)


def quoted(marked):
    start = marked.index("[")
    end = marked.index("]") - 1
    return Quoted(marked.replace("[", "").replace("]", ""), start, end)


def denial(marked):
    q = quoted(marked)
    if negation_after(q.text, q.start, q.end):
        return "denied"
    return set_aside(q.text, q.start, q.end)


def ownership(marked):
    """What happens to a personal claim, in a team project, that repeats the quoted words."""
    q = quoted(marked)
    claim = q.text[q.start : q.end].removeprefix("I ")
    if not usable_for_personal_claim([q]) or borrowed_words(claim, [q]):
        return "rejected"
    return "review" if borrowed_words(claim, [q], sure=False) else "accepted"


# ---------------------------------------------------------------- given up without a "not"

GIVEN_UP = [
    "[GitLab CI setup] was set aside.",
    "[Continuous integration with GitLab CI] was set aside when the semester ended.",
    "[The forecast] was dropped after two weeks.",
    "[A web page for the results] was skipped.",
    "[Load tests with k6] were skipped for lack of time.",
    "[Load testing]: skipped",
    "[A Spanish translation] is planned for May.",
    "[Load testing with Locust], which we had prepared, was set aside.",
    "[A dark mode for the settings page] was shelved in April.",
    "[Push notifications with Firebase] were cancelled after the first demo.",
    "[The migration to PostgreSQL 16] has been put on hold.",
    "[End-to-end tests with Cypress] were left for later.",
    "[An export to Excel] was eventually abandoned.",
    "[Support for two languages] is out of scope.",
    "[Single sign-on with Okta] was postponed to next year.",
    "[User interviews with ten students] fell through.",
    "[The mobile version in Flutter] remains unfinished.",
    "[A nightly backup job] is still to be done.",
    "We skipped [load tests with Gatling] in the end.",
    "We had to abandon [the recommendation model in PyTorch].",
    "I ran out of time for [the accessibility review of the forms].",
    "We gave up on [offline maps with Mapbox].",
    "[Rate limiting with Redis]: postponed",
    "- [Monitoring with Grafana] (cancelled)",
    "| [Terraform setup] | skipped |",
    "[The chat feature in Socket.IO] did not make it into the final version.",
    "[Docker Compose for the whole stack] was cut from the plan.",
    "[A plugin system] never got past a sketch.",
    "[Voice search in the kiosk] was scrapped before the demo.",
    "[An iOS release] was put off until summer.",
    "[The upgrade to Django 5] was soon given up.",
    "[Penetration testing of the login] is still to be done.",
    "[Integration with the campus calendar] has been postponed twice.",
    "I never got around to [unit tests for the importer].",
    "[The recommendation page] was dropped from the project in May.",
    "[A statistical analysis of the survey] was left unfinished.",
]
UNCLEAR = [
    "They dropped [the tutorial videos for new users].",
    "[The theme switcher] was dropped in week 5.",
    "[I built the mobile app], but it was shelved in May.",
    "[Two old widgets] were removed in March.",
]
# The same words about data, measures, features and finished work.
NOT_GIVEN_UP = [
    "[Load testing with Locust.] The forecast was set aside.",
    "[One of the two buildings] was set aside as a control group.",
    "[Broken uploads] were skipped by the importer.",
    "I wrote [the importer in Python] before the exporter was shelved.",
    "[Login with Google], and the old session code was shelved.",
    "[Sprites] are abandoned when they leave the screen.",
    "[20% of the clips] were set aside for testing.",
    "[Rows with missing values] were dropped.",
    "[Blank lines] are skipped.",
    "[The error rate] was cut to 2%.",
    "I wrote [the importer] and the exporter was set aside.",
    "[I built the importer], and the exporter was skipped.",
    "[A third of the recordings was set aside for testing].",
    "I set aside [20% of the rows as a holdout set].",
    "[Rows without a station code] were dropped with pandas.",
    "[Blank lines and comments] are skipped by the parser.",
    "[The response time] dropped to 80 ms after indexing.",
    "[The size of the Docker image] was cut by 60%.",
    "[Bookings] can be cancelled up to one hour before.",
    "[I wrote the cancel button and the refund rule].",
    "[I planned the sprints and wrote the release notes].",
    "[Reminders can be postponed by a day].",
    "[I removed dead code and unused dependencies].",
    "[Image loading is deferred until the page scrolls].",
    "[I built the importer in Python], and the old script was abandoned.",
    "[Outliers] were left out of the chart and listed below it.",
    "[I replaced the abandoned jQuery plugin with a React component].",
    "[I tested what happens when a job is cancelled].",
    "[The scheduler skips rooms that are closed].",
    "[I wrote 30 tests]; a planned load test was skipped.",
    "[We reserved two hours for code review every week].",
    "[Duplicate requests] were dropped by the queue.",
    "[I set up continuous integration with GitHub Actions].",
    "[I finished the unfinished importer of an older project].",
    "[Pending orders are shown first].",
    "[The incomplete forms are saved as drafts].",
    "[I designed the checkout, and shipping was added later].",
    "[Every tenth photo was put aside as a test sample].",
    "[I dropped the two columns that were empty].",
    "[Records of students who left were removed] before the merge.",
    "[The job is postponed when the queue is full].",
    "[I scheduled the posts so that cancelled events disappear].",
    "[Latency] was cut to a third by the cache.",
    "[I skipped the framework and wrote the router by hand].",
    "[We set aside two hours a week for pair programming].",
    "[Invalid votes] were left out by the counting script.",
    "[The game saves unfinished levels].",
    "[I wrote the abandoned-cart email].",
    "[I shelved books in the library simulation with a drag gesture].",
    "[The planner shows planned and finished tasks].",
    "[Tests that need a network] are skipped in CI.",
]


@pytest.mark.parametrize("marked", GIVEN_UP)
def test_work_that_was_given_up_is_denied(marked):
    assert denial(marked) == "denied"


@pytest.mark.parametrize("marked", UNCLEAR)
def test_a_person_decides_when_code_cannot_tell(marked):
    assert denial(marked) == "unclear"


@pytest.mark.parametrize("marked", NOT_GIVEN_UP)
def test_the_same_words_about_finished_work_deny_nothing(marked):
    assert denial(marked) == ""


@pytest.mark.parametrize(
    "marked",
    [
        "[Our backup script for the server] fell victim to the deadline.",
        "[Screen reader support] was sacrificed for speed.",
        "[Localization into Hindi] - discontinued",
    ],
)
@pytest.mark.xfail(strict=True, reason="known limit, reported in docs/evaluation.md")
def test_known_limits_of_indirect_denials(marked):
    assert denial(marked) == "denied"


@pytest.mark.parametrize(
    ("claim", "expected"),
    [
        ("Set aside continuous integration with GitLab CI when the semester ended", True),
        ("Continuous integration was set aside", True),
        ("Dropped the forecast after two weeks", True),
        ("Abandoned the mobile app in Flutter", True),
        ("Set aside 20% of the clips for testing", False),
        ("Dropped rows with missing values using pandas", False),
        ("Skipped blank lines in the parser", False),
        ("Planned the sprints and wrote the release notes", False),
        ("Built a cancel button for bookings", False),
        ("Cut the response time by 40%", False),
        ("Removed unused dependencies", False),
        ("Replaced the abandoned jQuery plugin", False),
    ],
)
def test_a_claim_that_says_it_was_given_up(claim, expected):
    assert says_not_done(claim) is expected


@pytest.mark.parametrize(
    ("claim", "quote", "expected"),
    [
        ("Set up GitLab CI", "GitLab CI setup was set aside.", "denied"),
        ("Worked on forecasts", "The forecast was dropped after two weeks.", "denied"),
        ("Built a theme switcher", "The theme switcher was dropped in week 5.", "unclear"),
        ("Wrote 26 tests", "I wrote 26 tests. Load testing was skipped.", ""),
        ("Dropped rows with gaps", "Rows with gaps were dropped.", ""),
        ("Kept a third of the recordings", "A third of the recordings was set aside.", ""),
    ],
)
def test_a_whole_sentence_is_read_too(claim, quote, expected):
    assert drops_set_aside(claim, [quote]) == expected


CI = "GitLab CI setup"


def solo(text, claim, quote, requirement):
    project = make_project(make_document(text))
    proposal = answer(highlight(claim, quote))
    return plan([project], [make_requirement("R1", requirement)], proposal, proposal)


@pytest.mark.parametrize("quote", [CI, "GitLab CI setup was set aside."])
def test_a_set_aside_task_supports_no_completed_work(quote):
    with pytest.raises(InvalidModelOutputError) as caught:
        solo("GitLab CI setup was set aside.", "Completed GitLab CI setup", quote, "GitLab CI")
    assert any("NEGATION_" in problem for problem in caught.value.problems)


def test_saying_that_it_was_set_aside_covers_nothing():
    text = "GitLab CI setup was set aside."
    result = solo(text, "Set aside GitLab CI setup", text, "GitLab CI")
    assert result.coverage[0].status is CoverageStatus.NEEDS_REVIEW
    assert [f.code for f in result.highlights[0].review_flags] == ["SAYS_NOT_DONE"]


def test_when_it_is_unclear_the_student_decides():
    text = "The theme switcher was dropped in week 5."
    result = solo(text, "Built the theme switcher", "The theme switcher", "Theme switcher")
    assert result.coverage[0].status is CoverageStatus.NEEDS_REVIEW


def test_data_that_was_set_aside_is_finished_work():
    text = "20% of the clips were set aside for testing with pytest."
    result = solo(text, "Set aside 20% of the clips for testing", text, "Testing")
    assert result.coverage[0].status is CoverageStatus.COVERED


# ---------------------------------------------------------------- credited without a verb

THEIRS = [
    "Credits: [sound by Pablo]",
    "[The booking API in Django] was built by our team.",
    "[room server in Elixir by Priya Nair]",
    "Who did what: editor by Lars Holm, [room server in Elixir] by Priya Nair, schema by me.",
    "My partner [implemented snapshotting].",
    "[The scheduler was written in Go] by Ana Ruiz.",
    "Tobias wrote [the notification service with Kafka].",
    "The app has a map and [a room server in Elixir] by Priya Nair.",
    "[chat server in Go by Priya Nair]",
    "[booking page in Spring by Priya Nair]",
    "[Payment service in Kotlin] by Amara Diallo.",
    "[login screen by Mateusz Kowalski]",
    "Parts: [search API in Rust by Hye-jin Park], front end by me.",
    "Credits: [level editor by Jonas Weber], physics by me, music by Dana Levi",
    "- [Recommendation engine in Scala] by Nadia Rahman",
    "My teammate wrote [the import job for the exam dates].",
    "[The import job for the exam dates] was written by my teammate.",
    "Yusuf implemented [the caching layer with Redis].",
    "[The caching layer with Redis] was implemented by Yusuf Demir.",
    "Our team lead set up [the Kubernetes cluster].",
    "We built [the importer in Rust with 12 tests].",
    "[the parser] that Olga wrote",
    "Two classmates and I designed [the database schema].",
    "Grace Oduya did [the data cleaning in R].",
    "[inventory screen in Compose by Tunde Bakare]",
    "We split it up: [graph layout in D3 by Eun-ji Choi], tooltips by Pablo, data by me.",
    "Henrik wrote [the migration scripts in SQL].",
    "[the onboarding flow] designed by my classmate",
    "Three teammates and I built [the booking API in Django].",
    "Our team ran [a usability study with 12 users].",
    "Marta Nowak was responsible for [the audio engine in C++].",
    "[Map tiles] were prepared by Kwame Mensah.",
]
PERHAPS_THEIRS = [
    "[sound effects by SAM OKORO]",
    # The student's own work: the rule cannot tell, and it costs a review.
    "[Implemented the algorithm from a lecture by Barbara Liskov].",
    "Credits: level editor by Jonas Weber, physics by me, [music by Dana Levi]",
    "Chart page: Rafael Souza. [Map page: Ingrid Larsen].",
    "We split it up: graph layout in D3 by Eun-ji Choi, [tooltips by Pablo], data by me.",
]
# Nothing here gives the quoted work to somebody else.
MINE = [
    "[Platform: Raspberry Pi]",
    "[The model was tested on data sent by Jonas Weber].",
    "[I tested on phones by Samsung Electronics].",
    "I read my partner's notes and wrote [the parser in Rust].",
    "Who did what: editor by Lars Holm, [database schema and score board by me], sound by SAM OKO.",
    "[The app has a map] and a room server in Elixir by Priya Nair.",
    "[Wrote 42 tests], which my partner reviewed.",
    "[I tested the scheduler] written in Go by Sam Lee.",
    "[Results are sorted by Last Name].",
    "Parts: search API in Rust by Hye-jin Park, [front end in Vue by me].",
    "[I integrated the payment service] by Amara Diallo.",
    "[I wrote the importer], which my teammate reviewed.",
    "[Results are sorted by Course Title] on the search page.",
    "[Sales by Region are shown as a bar chart].",
    "[I implemented Raft from the paper by Diego Ongaro].",
    "[The map uses icons by Font Awesome].",
    "[I grouped the rows by Student ID].",
    "[The search page filters by Due Date].",
    "[I cleaned the weather data by Open Meteo].",
    "[The API is hosted by Digital Ocean].",
    "[I built the form step by step with React Hook Form].",
    "My partner wrote the parser and [I wrote the type checker].",
    "[I wrote 42 tests] that our CI runs.",
    "In our app, [the search page uses Elasticsearch].",
    "[I designed the schema], and Olga wrote the queries.",
    "[I fixed the bug reported by Jonas Weber].",
    "[I replaced the login screen by Mateusz with a new one].",
    "[The timetable is grouped by Week and Room].",
    "We split it up: graph layout by Eun-ji Choi, [data cleaning in pandas by me].",
    "[I connected the ranking service] by Farah Siddiqui.",
    "[I rewrote the parser from the book by Robert Nystrom].",
    "[I fixed two issues found by Henrik Olsen].",
    "[The list is ordered by Due Date].",
    "[I cached the responses sent by the Open Library API].",
    "[The trips are grouped by Bus Line].",
    "[I drew the icons] and the sound was made by Pablo.",
    "[I measured the error by hand and by script].",
    "[The chart of costs by Department uses D3].",
    "[I deployed the app to a server run by Hetzner].",
    "[I designed the schema that Marta Nowak reviewed].",
]


@pytest.mark.parametrize("marked", THEIRS)
def test_work_of_others_supports_no_personal_claim(marked):
    assert ownership(marked) == "rejected"


@pytest.mark.parametrize("marked", PERHAPS_THEIRS)
def test_unresolved_ownership_needs_review(marked):
    assert ownership(marked) == "review"


@pytest.mark.parametrize("marked", MINE)
def test_own_work_is_not_taken_away(marked):
    assert ownership(marked) == "accepted"


@pytest.mark.parametrize(
    "marked",
    [
        "[The ranking service in Scala], by Farah Siddiqui, runs every night.",
        "[The audio engine] (Marta Nowak) streams in chunks.",
        "[UI]: done by the other student in the group.",
        "Priya Nair: [room server in Elixir].",
        "[room server in elixir by priya nair]",
    ],
)
@pytest.mark.xfail(strict=True, reason="known limit, reported in docs/evaluation.md")
def test_known_limits_of_credits(marked):
    assert ownership(marked) != "accepted"


@pytest.mark.parametrize("marked", ["[The report is generated by default at midnight]."])
@pytest.mark.xfail(strict=True, reason="known limit, reported in docs/evaluation.md")
def test_known_false_alarms_of_credits(marked):
    assert ownership(marked) == "accepted"


def test_every_item_of_a_list_has_its_own_owner():
    text = "Who did what: editor by Lars Holm, room server in Elixir by Priya Nair, schema by me."
    assert credited_people(text) == ["Lars Holm", "Priya Nair"]
    whole = [Quoted(text, 0, len(text))]
    assert borrowed_words("Worked with Elixir", whole) == ["Elixir"]
    assert borrowed_words("Designed the schema", whole) == []


def test_a_verb_of_the_student_may_name_a_part_by_somebody_else():
    quote = ["I integrated the room server in Elixir by Priya Nair."]
    assert borrowed_words("Integrated the room server", quote) == []
    assert borrowed_words("Built the room server", quote) == ["room", "server"]


def test_a_result_of_somebody_elses_part_is_no_ground_for_numbers():
    text = "The app has a map and a room server in Elixir for 12 rooms by Priya Nair."
    (usable,) = usable_for_personal_claim([Quoted(text, 0, len(text))])
    assert "map" in usable
    assert "12" not in usable


def test_in_a_solo_project_a_first_name_is_settled_by_the_student_too():
    text = "A map with a route planner by Pablo"
    result = solo(text, "Built a map with a route planner", text, "Route planner")
    assert result.coverage[0].status is CoverageStatus.NEEDS_REVIEW


MARKED = (
    Contribution(contribution_id="c1", text="Server work", mark=ContributionMark.MINE),
    Contribution(contribution_id="c2", text="Schema", mark=ContributionMark.MINE),
)


def team(text, claim, quote, requirement="Elixir"):
    project = make_project(make_document(text), is_team=True, team_size=3, contributions=MARKED)
    proposal = answer(highlight(claim, quote, contribution_id="c1"))
    return plan([project], [make_requirement("R1", requirement)], proposal, proposal)


LIST = (
    "Who did what: room server in Elixir by Priya Nair, tooltips by Pablo, database schema by me."
)


@pytest.mark.parametrize(
    "quote", ["room server in Elixir by Priya Nair", "room server in Elixir", LIST]
)
def test_a_verbless_credit_supports_no_personal_claim(quote):
    with pytest.raises(InvalidModelOutputError) as caught:
        team(LIST, "Built the room server in Elixir", quote)
    assert any("PERSONAL_FROM_TEAM_SOURCE" in problem for problem in caught.value.problems)


def test_the_students_own_item_of_the_list_still_counts():
    result = team(LIST, "Designed the database schema", "database schema by me", "Database schema")
    assert result.coverage[0].status is CoverageStatus.COVERED


def test_a_single_first_name_is_for_the_student_to_settle():
    text = "A map with a route planner by Pablo"
    result = team(text, "Built a map with a route planner", text, "Route planner")
    assert result.coverage[0].status is CoverageStatus.NEEDS_REVIEW
    flag = next(f for f in result.highlights[0].review_flags if f.code == "NAMED_PERSON")
    assert "Pablo" in flag.message


def test_team_wording_may_still_use_the_credited_part():
    project = make_project(make_document(LIST), is_team=True, team_size=3, contributions=MARKED)
    proposal = answer(
        highlight(
            "With my team, built a room server in Elixir",
            "room server in Elixir by Priya Nair",
            attribution="team",
        )
    )
    result = plan([project], [make_requirement("R1", "Elixir")], proposal)
    assert result.coverage[0].status is CoverageStatus.COVERED


@pytest.mark.parametrize(
    ("text", "claim", "quote"),
    [
        (
            "My partner implemented snapshotting for the log.",
            "Implemented snapshotting for the log",
            "implemented snapshotting for the log",
        ),
        (
            "The scheduler was written in Go by Ana Ruiz.",
            "Wrote the scheduler in Go",
            "The scheduler was written in Go",
        ),
        (
            "We built the importer in Rust with 12 tests.",
            "Built the importer in Rust with 12 tests",
            "built the importer in Rust with 12 tests",
        ),
    ],
)
def test_cutting_the_name_off_a_quote_does_not_help(text, claim, quote):
    """Who did it was read from the quote alone, so a quote that stopped before the name passed."""
    with pytest.raises(InvalidModelOutputError) as caught:
        team(text, claim, quote, claim)
    assert any("PERSONAL_FROM_TEAM_SOURCE" in problem for problem in caught.value.problems)
