"""What an uploaded file is, and the text that is kept from it.

An upload is untrusted. Only its text is kept: Markdown and plain text as UTF-8, a PDF as the
text of its pages, a dependency file as it is. Anything else is refused with a sentence for
the student. The rules for names are the ones the browser applies first
(frontend/src/upload.ts); this is the check that counts.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

from pypdf import PdfReader

from portfolio_ai.domain import MAX_DOCUMENT_CHARS, DocumentKind

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PATH_CHARS = 200  # domain.OneLine

# Read by code for facts. Never split into passages, embedded or sent to the model.
MANIFESTS = frozenset(
    {
        "requirements.txt",
        "pyproject.toml",
        "package.json",
        "go.mod",
        "cargo.toml",
        "pom.xml",
        "build.gradle",
        "docker-compose.yml",
        "docker-compose.yaml",
        "compose.yml",
        "compose.yaml",
    }
)
TEXT_EXTENSIONS = frozenset({"md", "markdown", "txt", "pdf"})


class UploadRefused(Exception):
    """The message is shown to the student as it is."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Upload:
    path: str
    kind: DocumentKind
    text: str
    # A detail to show beside a file that is used, for example "text PDF, 9 pages".
    note: str | None = None


def read_upload(filename: str, data: bytes) -> Upload:
    """The kind and the text of one uploaded file, or `UploadRefused`."""
    # Only the last part of a path is kept, so a name cannot point outside the project.
    name = " ".join(re.split(r"[\\/]", filename)[-1].replace("\x00", " ").split())
    if not name:
        raise UploadRefused("The file needs a name.")
    if len(name) > MAX_PATH_CHARS:
        raise UploadRefused(f"Keep the file name under {MAX_PATH_CHARS} characters.")
    if not data:
        raise UploadRefused(f"{name} is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadRefused(
            f"{name} is larger than 5 MB. Upload the text part, such as the README or report.",
            status=413,
        )

    kind = _kind(name)
    if name.lower().endswith(".pdf"):
        text, pages = _pdf_text(name, data)
        note = f"text PDF, {pages} page{'' if pages == 1 else 's'}"
    else:
        text, note = _plain_text(name, data), None
    if not text.strip():
        raise UploadRefused(f"{name} is empty.")
    if len(text) > MAX_DOCUMENT_CHARS:
        raise UploadRefused(
            f"{name} is longer than {MAX_DOCUMENT_CHARS:,} characters. "
            "Upload the part that describes the project."
        )
    return Upload(path=name, kind=kind, text=text, note=note)


def _kind(name: str) -> DocumentKind:
    lower = name.lower()
    if lower in MANIFESTS:
        return DocumentKind.MANIFEST
    extension = lower.rpartition(".")[2] if "." in lower else ""
    if extension not in TEXT_EXTENSIONS:
        raise UploadRefused(
            f"{name} cannot be read. Upload Markdown, plain text, a text-based PDF or a "
            "dependency file such as requirements.txt."
        )
    if re.match(r"readme(\.|$)", lower):
        return DocumentKind.README
    if "report" in lower or extension == "pdf":
        return DocumentKind.REPORT
    return DocumentKind.NOTES


def _plain_text(name: str, data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = "\x00"
    if "\x00" in text:
        raise UploadRefused(f"{name} is not text in UTF-8. Save it as UTF-8 and upload it again.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _pdf_text(name: str, data: bytes) -> tuple[str, int]:
    """The text of each page, with a form feed between pages so that citations get page numbers."""
    pages: list[str] = []
    length = 0
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise UploadRefused(f"{name} is protected with a password. Upload a copy without one.")
        for page in reader.pages:
            text = (page.extract_text() or "").replace("\f", " ").replace("\x00", " ")
            pages.append(text.replace("\r\n", "\n").replace("\r", "\n").strip() + "\n")
            length += len(pages[-1])
            if length > MAX_DOCUMENT_CHARS:
                break  # refused by the caller; no need to read the rest
    except UploadRefused:
        raise
    except Exception as error:  # a damaged file makes pypdf raise many kinds of error
        raise UploadRefused(f"{name} could not be read as a PDF.") from error
    if not any(page.strip() for page in pages):
        raise UploadRefused(
            f"{name} has no text that can be read. A scanned PDF is a picture of the text; "
            "upload a text-based PDF."
        )
    return "\f".join(pages), len(pages)


# ---------------------------------------------------------------- README checklist

_HEADING = re.compile(r"^#{1,6}\s+(?P<title>.*?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(?:```|~~~)")
_SECTIONS = {
    "purpose": r"purpose|about|overview|introduction|what it does|description|summary|motivation",
    "role": r"my (?:role|part|contributions?|work)|what i (?:did|built)|contributions?|"
    r"who did what|responsibilit|roles?",
    "tech": r"tech|stack|built with|tools|architecture|dependenc|librar|framework|languages?",
    "results": r"results?|outcomes?|evaluation|performance|findings|impact|metrics|benchmarks?",
    "run": r"run|usage|getting started|install|set ?up|quick ?start|how to use|build|deploy",
}
_PATTERNS = {
    name: re.compile(rf"\b(?:{words})", re.IGNORECASE) for name, words in _SECTIONS.items()
}


def readme_checklist(text: str, *, is_team: bool) -> dict[str, bool]:
    """Which of five sections a README has, judged by its headings.

    It says whether a section is there, never whether it is good or true. A section counts
    when its heading has text under it. Text under the title, before any other heading, counts
    as the purpose. In a solo project the role needs no section: all of it is the student's.
    """
    found = dict.fromkeys(_SECTIONS, False)
    found["role"] = not is_team
    current = ["purpose"]  # until the first heading below the title
    in_code = False
    headings = 0
    for line in text.splitlines():
        if _FENCE.match(line):
            in_code = not in_code
        heading = None if in_code else _HEADING.match(line)
        if heading:
            headings += 1
            if headings == 1 and line.startswith("# "):
                continue  # the title of the README: what follows it is still the introduction
            title = heading["title"]
            current = [name for name, pattern in _PATTERNS.items() if pattern.search(title)]
        elif line.strip():
            for name in current:
                found[name] = True
    return found
