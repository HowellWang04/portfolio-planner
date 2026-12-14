"""Reading an uploaded file: its kind, its text, and the README checklist."""

from __future__ import annotations

import pytest
from conftest import FIXTURES

from app.uploads import MAX_UPLOAD_BYTES, UploadRefused, read_upload, readme_checklist
from portfolio_ai.chunking import split_document
from portfolio_ai.domain import MAX_DOCUMENT_CHARS, DocumentKind, SourceDocument


def make_pdf(*pages: str) -> bytes:
    """A small PDF with one line of text on each page. An empty string makes a page with none."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>"
            ).encode()
        )
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode() if text else b""
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    out += b"startxref\n%d\n%%%%EOF\n" % xref
    return bytes(out)


def refusal(filename: str, data: bytes) -> UploadRefused:
    with pytest.raises(UploadRefused) as caught:
        read_upload(filename, data)
    return caught.value


# ---------------------------------------------------------------- what kind of file it is


@pytest.mark.parametrize(
    ("filename", "kind"),
    [
        ("README.md", DocumentKind.README),
        ("readme.txt", DocumentKind.README),
        ("Readme.markdown", DocumentKind.README),
        ("final-report.md", DocumentKind.REPORT),
        ("notes.md", DocumentKind.NOTES),
        ("readme-old.md", DocumentKind.NOTES),  # only README itself is the README
        ("requirements.txt", DocumentKind.MANIFEST),
        ("package.json", DocumentKind.MANIFEST),
        ("go.mod", DocumentKind.MANIFEST),
        ("Docker-Compose.YML", DocumentKind.MANIFEST),
    ],
)
def test_the_name_decides_the_kind(filename: str, kind: DocumentKind):
    upload = read_upload(filename, b"fastapi==0.115.0\n")
    assert (upload.path, upload.kind, upload.note) == (filename, kind, None)


@pytest.mark.parametrize(
    "filename",
    ["diagram.png", "analysis.ipynb", "main.py", ".env", "secrets.yaml", "notes", "data.json"],
)
def test_a_file_that_is_not_text_or_a_dependency_file_is_refused(filename: str):
    error = refusal(filename, b"anything")
    assert error.status == 422
    assert str(error).startswith(f"{filename} cannot be read. Upload Markdown, plain text,")


def test_only_the_last_part_of_a_path_is_kept():
    assert read_upload("docs/design.md", b"Design.").path == "design.md"
    assert read_upload("..\\..\\etc\\notes.txt", b"Notes.").path == "notes.txt"
    assert read_upload("my\r\nnotes.md", b"Notes.").path == "my notes.md"
    assert str(refusal("docs/", b"x")) == "The file needs a name."
    assert str(refusal("x" * 198 + ".md", b"x")) == "Keep the file name under 200 characters."


# ---------------------------------------------------------------- its text


def test_text_is_utf8_with_unix_line_ends():
    upload = read_upload("notes.md", "\ufeffRéduit le temps.\r\n学生 🙂\rEnd.\n".encode())
    assert upload.text == "Réduit le temps.\n学生 🙂\nEnd.\n"


@pytest.mark.parametrize("data", ["Résumé".encode("latin-1"), b"PK\x03\x04\x00\x00binary"])
def test_a_file_that_is_not_utf8_text_is_refused(data: bytes):
    assert str(refusal("notes.txt", data)) == (
        "notes.txt is not text in UTF-8. Save it as UTF-8 and upload it again."
    )


def test_an_empty_file_and_one_that_is_too_large_or_too_long_are_refused():
    assert str(refusal("notes.md", b"")) == "notes.md is empty."
    assert str(refusal("notes.md", b" \n\t\n")) == "notes.md is empty."

    too_large = refusal("notes.md", b"x" * (MAX_UPLOAD_BYTES + 1))
    assert too_large.status == 413
    assert str(too_large).startswith("notes.md is larger than 5 MB.")

    assert read_upload("notes.md", b"x" * MAX_DOCUMENT_CHARS).text  # the longest that is kept
    too_long = refusal("notes.md", b"x" * (MAX_DOCUMENT_CHARS + 1))
    assert str(too_long).startswith("notes.md is longer than 200,000 characters.")


# ---------------------------------------------------------------- PDF


def test_a_pdf_becomes_the_text_of_its_pages_and_passages_get_page_numbers():
    pdf = make_pdf("Leader election in Go.", "Results: 40 tests.")
    upload = read_upload("final-report.pdf", pdf)
    assert (upload.kind, upload.note) == (DocumentKind.REPORT, "text PDF, 2 pages")
    assert upload.text == "Leader election in Go.\n\fResults: 40 tests.\n"

    document = SourceDocument(
        document_id="d-1", student_id="riley", project_id="p-1", kind=upload.kind,
        path=upload.path, text=upload.text,
    )
    assert [(p.page, p.text) for p in split_document(document)] == [
        (1, "Leader election in Go."),
        (2, "Results: 40 tests."),
    ]
    assert read_upload("one.pdf", make_pdf("Only page.")).note == "text PDF, 1 page"


def test_a_pdf_with_no_text_or_one_that_is_damaged_is_refused():
    assert str(refusal("scan.pdf", make_pdf("", ""))).startswith(
        "scan.pdf has no text that can be read. A scanned PDF is a picture of the text;"
    )
    for data in (b"%PDF-1.4\nnot really a pdf", b"plain text with a pdf name", make_pdf("x")[:150]):
        assert str(refusal("report.pdf", data)) == "report.pdf could not be read as a PDF."


def test_a_pdf_with_too_much_text_is_refused():
    pages = ["word " * 2000] * (MAX_DOCUMENT_CHARS // 10_000 + 1)
    assert str(refusal("long.pdf", make_pdf(*pages))).startswith(
        "long.pdf is longer than 200,000 characters."
    )


# ---------------------------------------------------------------- README checklist


def checklist(text: str, *, is_team: bool = True) -> str:
    """The sections found, as one word, for example 'purpose tech run'."""
    found = readme_checklist(text, is_team=is_team)
    return " ".join(name for name, there in found.items() if there)


@pytest.mark.parametrize(
    ("readme", "found"),
    [
        ("riley/course-planner", "purpose role tech results run"),
        ("riley/raft-kv", "purpose role results"),
        ("riley/dorm-energy", "purpose tech"),
        ("jordan/movie-recommender", "purpose role results"),
        ("jordan/seat-finder", "purpose"),
    ],
)
def test_the_checklist_reads_the_headings_of_a_readme(readme: str, found: str):
    text = (FIXTURES / "libraries" / readme / "README.md").read_text(encoding="utf-8")
    assert checklist(text) == found


def test_a_solo_project_needs_no_section_for_the_role():
    text = (FIXTURES / "libraries/riley/bike-rack-map/README.md").read_text(encoding="utf-8")
    assert checklist(text, is_team=True) == "purpose tech run"
    assert checklist(text, is_team=False) == "purpose role tech run"


def test_a_section_counts_only_when_there_is_text_under_its_heading():
    assert checklist("# Bot\n\n## Results\n\n## How to run\n") == ""
    assert checklist("# Bot\n\n## Results\n\n## How to run\n\nnpm start\n") == "run"
    assert checklist("Just one line about the bot.\n") == "purpose"
    assert checklist("") == ""


def test_a_comment_in_a_code_block_is_not_a_heading():
    text = "# Bot\n\n## Notes\n\n```sh\n# install and run the results\nmake\n```\n"
    assert checklist(text) == ""
    assert checklist("# Build tools\n\nA dashboard.\n") == "purpose"  # the title is not a section
