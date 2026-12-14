"""The labeling kit: neutral material, strict checks, and nothing filled in for people."""

import csv
import re
import sys

import pytest
from conftest import REPO

sys.path.insert(0, str(REPO / "eval"))

import labeling
from portfolio_ai.domain import REVIEW_FIRST

SHEET = labeling.read(labeling.SHEET)


def filled(**changes):
    values = {
        "supported_yes_no": "yes",
        "attribution_ok_yes_no": "yes",
        "relevance_0_to_2": "2",
        "labeler": "AB",
    }
    return [{**row, **values, **changes} for row in SHEET]


def save(path, rows, encoding="utf-8"):
    with path.open("w", newline="", encoding=encoding) as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return str(path)


def test_the_packet_is_current_and_covers_every_row():
    text = labeling.PACKET.read_text(encoding="utf-8")
    assert text == labeling.packet()
    numbers = [int(n) for n in re.findall(r"^#### Row (\d+)$", text, re.M)]
    assert numbers == list(range(2, len(SHEET) + 2))


def test_the_packet_suggests_no_answer():
    text = labeling.PACKET.read_text(encoding="utf-8")
    for code in (*REVIEW_FIRST, "VERSION_CONFLICT", "DUPLICATE_HIGHLIGHT", "needs_review"):
        assert code not in text
    assert not re.search(r"\b(?:passed|failed) (?:the )?checks?\b", text)
    assert "not my skills" not in text


def test_the_packet_holds_every_quoted_line():
    """A labeler can judge a row without opening another file."""
    text = " ".join(re.sub(r"^ *\d+  ", "", labeling.PACKET.read_text(), flags=re.M).split())
    for row in SHEET:
        for quote in filter(None, row["quotes"].split(" | ")):
            assert quote in text, quote


def test_the_sheet_in_the_repository_has_no_invented_answers():
    for column in (*labeling.ANSWERS, "labeler"):
        assert {row[column] for row in SHEET} == {""}


def test_a_complete_copy_is_accepted_even_from_a_spreadsheet(tmp_path):
    path = save(tmp_path / "a.csv", filled(supported_yes_no="Yes "), encoding="utf-8-sig")
    assert labeling.main(["check", path]) == 0


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"supported_yes_no": ""}, "supported_yes_no must be one of"),
        ({"supported_yes_no": "maybe"}, "supported_yes_no must be one of"),
        ({"relevance_0_to_2": "3"}, "relevance_0_to_2 must be one of"),
        ({"labeler": ""}, "labeler is empty"),
        ({"highlight": "Something else"}, "highlight changed"),
    ],
)
def test_incomplete_or_changed_copies_are_refused(tmp_path, capsys, change, message):
    rows = filled()
    rows[3] = {**rows[3], **change}
    assert labeling.main(["check", save(tmp_path / "a.csv", rows)]) == 2
    out = capsys.readouterr().out
    assert "Row 5" in out
    assert message in out


def test_a_copy_with_a_missing_row_is_refused(tmp_path, capsys):
    assert labeling.main(["check", save(tmp_path / "a.csv", filled()[1:])]) == 2
    assert "51 rows; the sheet has 52" in capsys.readouterr().out


def test_the_blank_sheet_is_not_complete(capsys):
    assert labeling.main(["check", str(labeling.SHEET)]) == 2


def test_comparing_lists_the_rows_to_discuss(tmp_path, capsys):
    second = filled(labeler="CD")
    second[0] = {**second[0], "supported_yes_no": "no"}
    paths = [save(tmp_path / "a.csv", filled()), save(tmp_path / "b.csv", second)]
    assert labeling.main(["compare", *paths]) == 0
    out = capsys.readouterr().out
    assert "supported_yes_no: same in 51 of 52 rows" in out
    assert "1 row(s) to discuss" in out
    assert "row 2: supported_yes_no" in out


def test_kappa_is_agreement_beyond_chance():
    assert labeling.kappa(["yes", "no", "yes", "no"], ["yes", "no", "yes", "no"]) == 1
    assert labeling.kappa(["yes", "no", "yes", "no"], ["no", "yes", "no", "yes"]) == -1
    assert labeling.kappa(["yes", "yes", "no", "no"], ["yes", "no", "yes", "no"]) == 0
    assert labeling.kappa(["yes", "yes"], ["yes", "yes"]) is None


def test_a_highlight_is_unsupported_if_its_meaning_or_attribution_is_wrong():
    rows = filled()
    rows[0] = {**rows[0], "supported_yes_no": "no", "attribution_ok_yes_no": "no"}
    rows[1] = {**rows[1], "attribution_ok_yes_no": "no", "relevance_0_to_2": "0"}
    dropped = next(i for i, r in enumerate(rows) if r["shown"] == "no")
    rows[dropped] = {**rows[dropped], "supported_yes_no": "no", "attribution_ok_yes_no": "n/a"}
    result = labeling.rates(rows)
    assert (result["shown"], result["unsupported_shown"]) == (51, 2)
    assert (result["proposed"], result["unsupported_proposed"]) == (52, 3)
    assert result["mean_relevance"] == pytest.approx(100 / 51, abs=0.01)


def test_wrong_use_explains_itself(capsys):
    assert labeling.main([]) == 2
    assert labeling.main(["compare", "one"]) == 2
    assert "packet" in capsys.readouterr().out
