"""Facts that code reads from dependency manifests, and what can be compared with them.

A fact says what a project declares. It never says who worked on that part or how well the
student knows the tool, so facts are shown as clues and are kept out of every model prompt.
"""

from __future__ import annotations

import json
import re
import tomllib
from bisect import bisect_left
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from .domain import (
    DocumentKind,
    FactKind,
    ObservedFact,
    Project,
    Requirement,
    SourceDocument,
)

MAX_FACTS_PER_DOCUMENT = 200

_NAME = re.compile(r"^[@A-Za-z0-9][@A-Za-z0-9._/-]{0,100}$")
_COMPARATOR = r"(?:===|==|~=|!=|>=|<=|[\^~<>=])?\s*v?[0-9*xX][0-9A-Za-z.*+-]{0,30}"
_SPEC = re.compile(rf"^{_COMPARATOR}(?:\s*(?:,|\|\||\s)\s*{_COMPARATOR}){{0,5}}$")
_REQUIREMENT_LINE = re.compile(
    r"^\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*"
    r"(?P<spec>(?:(?:===|==|~=|!=|>=|<=|>|<)\s*[^\s;#,]+\s*,?\s*)*)(?:;.*|#.*)?$"
)

# (line, kind, name, version spec)
_Row = tuple[int, FactKind, str, str]


def parse_facts(document: SourceDocument) -> list[ObservedFact]:
    """Facts from one manifest. Unknown or malformed manifests give no facts, never a guess."""
    parser = _PARSERS.get(_basename(document.path))
    if document.kind is not DocumentKind.MANIFEST or parser is None:
        return []
    facts: list[ObservedFact] = []
    seen: dict[str, int] = {}
    for line, kind, name, spec in parser(document.text):
        if not _NAME.match(name) or len(facts) >= MAX_FACTS_PER_DOCUMENT:
            continue
        slug = re.sub(r"[^A-Za-z0-9._-]", "-", name).strip("-") or "fact"
        seen[slug] = seen.get(slug, 0) + 1
        suffix = f"-{seen[slug]}" if seen[slug] > 1 else ""
        facts.append(
            ObservedFact(
                fact_id=f"{document.snapshot_id}!{slug}{suffix}",
                student_id=document.student_id,
                project_id=document.project_id,
                document_id=document.document_id,
                document_version=document.version,
                path=document.path,
                line=line,
                kind=kind,
                name=name,
                version_spec=spec.strip() if _SPEC.match(spec) else "",
            )
        )
    return facts


# ---------------------------------------------------------------- manifest parsers

# Uploaded files are untrusted: besides syntax errors, parsers raise ValueError for numbers with
# thousands of digits and RecursionError for deep nesting.
_PARSE_ERRORS = (ValueError, RecursionError)


def _requirements_txt(text: str) -> list[_Row]:
    rows: list[_Row] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith(("#", "-")) or "://" in line:
            continue
        match = _REQUIREMENT_LINE.match(line)
        if match:
            spec = match["spec"].strip().rstrip(",").replace(" ", "")
            rows.append((number, FactKind.DEPENDENCY, match["name"], spec))
    return rows


def _package_json(text: str) -> list[_Row]:
    try:
        data = json.loads(text)
    except _PARSE_ERRORS:
        return []
    rows: list[_Row] = []
    if not isinstance(data, dict):
        return rows
    for section in ("dependencies", "devDependencies"):
        entries = data.get(section)
        if not isinstance(entries, dict):
            continue
        section_at = text.find(f'"{section}"')
        for name, spec in entries.items():
            at = text.find(f'"{name}"', max(section_at, 0))
            line = text.count("\n", 0, max(at, 0)) + 1
            rows.append((line, FactKind.DEPENDENCY, name, spec if isinstance(spec, str) else ""))
    return rows


def _go_mod(text: str) -> list[_Row]:
    rows: list[_Row] = []
    in_require = False
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("//")[0].strip()
        if match := re.match(r"^go\s+(\d+(?:\.\d+)*)$", line):
            rows.append((number, FactKind.RUNTIME, "Go", match.group(1)))
        elif line.startswith("require ("):
            in_require = True
        elif in_require and line == ")":
            in_require = False
        else:
            body = line.removeprefix("require ") if line.startswith("require ") else line
            match = re.match(r"^(\S+)\s+(v\S+)$", body)
            if match and (in_require or line.startswith("require ")):
                rows.append((number, FactKind.DEPENDENCY, match.group(1), match.group(2)))
    return rows


def _pyproject(text: str) -> list[_Row]:
    try:
        project = tomllib.loads(text).get("project", {})
    except _PARSE_ERRORS:
        return []
    rows: list[_Row] = []
    if not isinstance(project, dict):
        return rows
    lines = _TomlLines(text)
    requires = project.get("requires-python")
    if isinstance(requires, str) and (line := lines.of_value("requires-python", requires)):
        rows.append((line, FactKind.RUNTIME, "Python", requires))
    dependencies = project.get("dependencies", [])
    entries = dependencies if isinstance(dependencies, list) else []
    for entry, line in zip(entries, lines.of_entries("dependencies", entries), strict=True):
        match = _REQUIREMENT_LINE.match(entry) if isinstance(entry, str) else None
        # A line that cannot be found is never guessed: the fact is left out.
        if match and line:
            spec = match["spec"].strip().rstrip(",").replace(" ", "")
            rows.append((line, FactKind.DEPENDENCY, match["name"], spec))
    return rows


_TOML_TOKEN = re.compile(
    r'#[^\n]*|"""(?:\\.|[^\\])*?"""|' r"'''.*?'''" r'|"(?:\\.|[^"\\\n])*"' r"|'[^'\n]*'", re.S
)


class _TomlLines:
    """Where the keys and strings of a pyproject file are. `tomllib` does not say.

    Comments and strings are blanked out first, so that a name in a comment, a description or
    another table is never taken for the entry itself.
    """

    def __init__(self, text: str) -> None:
        self._strings: list[int] = []
        self._by_value: dict[str, list[int]] = {}
        self._newlines = [match.start() for match in re.finditer(r"\n", text)]
        masked = list(text)
        for match in _TOML_TOKEN.finditer(text):
            if not match.group().startswith("#"):
                self._strings.append(match.start())
                self._by_value.setdefault(match.group()[1:-1], []).append(match.start())
            for at in range(match.start(), match.end()):
                if masked[at] != "\n":
                    masked[at] = " "
        self._masked = "".join(masked)

    def of_value(self, key: str, value: str) -> int:
        """The line of `key` in the project table, or 0."""
        span = self._value_span(key)
        if span is None:
            return self._only_string(value)
        return self._line(span[0])

    def of_entries(self, key: str, entries: Sequence[object]) -> list[int]:
        """The line of every entry of an array in the project table, 0 for an unknown one."""
        span = self._value_span(key)
        if span is not None and self._masked[span[1] : span[1] + 1] == "[":
            end = self._masked.find("]", span[1])
            inside = [at for at in self._strings if span[1] < at < end]
            if len(inside) == len(entries):
                return [self._line(at) for at in inside]
        return [self._only_string(e) if isinstance(e, str) else 0 for e in entries]

    def _value_span(self, key: str) -> tuple[int, int] | None:
        """Offsets of the key and of its value, written in the table or as `project.key`."""
        headers = list(re.finditer(r"^[ \t]*\[[^\n]*\][ \t]*$", self._masked, re.M))
        for i, header in enumerate(headers):
            if re.fullmatch(r"\[\s*project\s*\]", header.group().strip()):
                end = headers[i + 1].start() if i + 1 < len(headers) else len(self._masked)
                return self._key(re.escape(key), header.end(), end)
        root_end = headers[0].start() if headers else len(self._masked)
        return self._key(rf"project\s*\.\s*{re.escape(key)}", 0, root_end)

    def _key(self, pattern: str, start: int, end: int) -> tuple[int, int] | None:
        match = re.compile(rf"^[ \t]*({pattern})[ \t]*=[ \t]*", re.M).search(
            self._masked, start, end
        )
        return (match.start(1), match.end()) if match else None

    def _only_string(self, value: str) -> int:
        """The line of a string that appears exactly once in the file, or 0."""
        found = self._by_value.get(value, [])
        return self._line(found[0]) if len(found) == 1 else 0

    def _line(self, at: int) -> int:
        return bisect_left(self._newlines, at) + 1


def _compose(text: str) -> list[_Row]:
    """Service names from a block-style compose file. Other styles give no facts."""
    rows: list[_Row] = []
    inside = False
    indent: int | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        depth = len(line) - len(line.lstrip(" "))
        if depth == 0:
            inside = re.match(r"^services:\s*(?:#.*)?$", line) is not None
            indent = None
            continue
        if not inside:
            continue
        indent = depth if indent is None else indent
        match = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*):\s*(?:#.*)?$", line)
        if depth == indent and match:
            rows.append((number, FactKind.SERVICE, match.group(1), ""))
    return rows


def _basename(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1].lower()


_PARSERS: dict[str, Callable[[str], list[_Row]]] = {
    "requirements.txt": _requirements_txt,
    "package.json": _package_json,
    "go.mod": _go_mod,
    "pyproject.toml": _pyproject,
    "docker-compose.yml": _compose,
    "docker-compose.yaml": _compose,
    "compose.yml": _compose,
    "compose.yaml": _compose,
}

# ---------------------------------------------------------------- clues for a requirement

_MANIFEST_TERMS = {
    "requirements.txt": {"python"},
    "pyproject.toml": {"python"},
    "package.json": {"javascript", "node", "npm"},
    "go.mod": {"golang"},
    "docker-compose.yml": {"docker", "compose", "container", "containers"},
    "docker-compose.yaml": {"docker", "compose", "container", "containers"},
    "compose.yml": {"docker", "compose", "container", "containers"},
    "compose.yaml": {"docker", "compose", "container", "containers"},
}
_ALIASES = {
    "sqlalchemy": {"sql", "database", "databases", "relational"},
    "pymysql": {"sql", "mysql", "database", "databases", "relational"},
    "psycopg": {"sql", "postgresql", "postgres", "database", "databases", "relational"},
    "pytest": {"test", "tests", "testing"},
    "vitest": {"test", "tests", "testing"},
    "jest": {"test", "tests", "testing"},
    "fastapi": {"rest", "api", "apis"},
    "flask": {"rest", "api", "apis"},
    "express": {"rest", "api", "apis"},
    "pandas": {"data", "analysis"},
    "scikit-learn": {"machine", "learning", "ml"},
}


def related_facts(
    requirement: Requirement, facts: Iterable[ObservedFact], *, limit: int = 3
) -> list[ObservedFact]:
    """Facts to show beside a requirement as clues. Never counted as supporting evidence."""
    raw = re.findall(r"[A-Za-z][A-Za-z0-9+#.-]*", f"{requirement.text} {requirement.posting_quote}")
    words = {w.lower().strip(".") for w in raw}
    if "Go" in raw:  # the language, not the verb
        words.add("golang")
    by_name: list[ObservedFact] = []
    by_manifest: list[ObservedFact] = []
    for fact in facts:
        name = "golang" if fact.name == "Go" else fact.name.lower()
        if name in words or words & _ALIASES.get(name, set()):
            by_name.append(fact)
        elif words & _MANIFEST_TERMS.get(_basename(fact.path), set()):
            by_manifest.append(fact)
    return (by_name + by_manifest)[:limit]


# ---------------------------------------------------------------- version conflicts


@dataclass(frozen=True, slots=True)
class VersionConflict:
    """A version a student wrote that a manifest in the same project contradicts."""

    project_id: str
    name: str
    stated: str
    stated_at: str
    # Where it is written, so that only a quote of these very words is flagged.
    snapshot_id: str
    start_char: int
    end_char: int
    fact: ObservedFact

    @property
    def message(self) -> str:
        return (
            f"{self.stated_at} says {self.name} {self.stated} (self-reported), but "
            f"{self.fact.path}, line {self.fact.line}, declares {self.fact.version_spec} "
            "(code-observed). Check which one is current."
        )


def find_version_conflicts(
    project: Project, facts: Iterable[ObservedFact]
) -> list[VersionConflict]:
    """Report only versions that can be compared directly.

    Only the newest version of each document counts. A tool that is absent from a manifest is not
    a contradiction, and neither is a range that cannot be compared, a version that the text names
    as past or as a minimum that is met, or one that another manifest of the project agrees with.
    """
    newest: dict[str, int] = {}
    for document in project.documents:
        newest[document.document_id] = max(document.version, newest.get(document.document_id, 0))
    declared: dict[tuple[FactKind, str], list[ObservedFact]] = {}
    for fact in facts:
        current = fact.document_version == newest.get(fact.document_id, fact.document_version)
        if fact.project_id == project.project_id and current:
            declared.setdefault((fact.kind, fact.name.lower()), []).append(fact)
    conflicts: list[VersionConflict] = []
    for same in declared.values():
        if not all(fact.version_spec for fact in same):
            continue
        pattern = _stated_version_pattern(same[0].name)
        for document in project.documents:
            if document.kind is DocumentKind.MANIFEST or (
                document.version != newest[document.document_id]
            ):
                continue
            for match in pattern.finditer(document.text):
                stated = match.group("version")
                if not _is_current_version(document.text, match, same[0].name):
                    continue
                at_least = _AT_LEAST.match(document.text, match.end()) is not None
                if not all(_contradicts(stated, fact, at_least=at_least) for fact in same):
                    continue
                line = document.text.count("\n", 0, match.start()) + 1
                conflicts.append(
                    VersionConflict(
                        project_id=project.project_id,
                        name=same[0].name,
                        stated=stated,
                        stated_at=f"{document.path}, line {line},",
                        snapshot_id=document.snapshot_id,
                        start_char=match.start(),
                        end_char=match.end(),
                        fact=same[0],
                    )
                )
    return conflicts


def _stated_version_pattern(name: str) -> re.Pattern[str]:
    flags = 0 if name == "Go" else re.I
    dotted = r"\d{1,4}(?:\.\d{1,6}){1,3}"
    # A bare whole number counts only where a version can stand ("React 18 with", "React 18."),
    # so "pytest 42 tests" is not read as a version.
    whole = r"\d{1,2}(?=\s*(?:[.,;:)\n]|$|\s(?:with|and|for|on|in|or|as|to)\b))"
    return re.compile(
        rf"(?<![\w@/.-]){re.escape(name)}\s+(?:version\s+|v)?"
        rf"(?P<version>{dotted}|{whole})(?![\w])",
        flags,
    )


# Package names that are also words, so that "click 3 and" is not read as a version.
_WORDLIKE = frozenset(
    """attrs black chalk click colors commander debug express got invoke moment next passport
    records request requests responses rich schedule sharp""".split()
)
_AT_LEAST = re.compile(
    r"\s*\+|\s+(?:or|and)\s+(?:newer|later|higher|above|up|upwards|greater)\b", re.I
)
_PAST_BEFORE = re.compile(
    r"(?:\b(?:from|unlike|than|since|until|before|not|never|no\s+longer|instead\s+of|rather\s+than"
    r"|compared\s+(?:to|with)|replac\w+|dropp?(?:ed|s|ing)?|previous(?:ly)?|former(?:ly)?"
    r"|original(?:ly)?|older?|legacy|earlier)|n['\u2019]t)\s+(?:\w+\s+){0,2}$",
    re.I,
)
_PAST_AFTER = re.compile(
    r"\s*(?:(?:→|->|to\b)\s*(?:\w+\s+)?v?\d"
    r"|(?:is|was|were|has\s+been)\s+(?:later\s+)?(?:replaced|dropped|removed|no\s+longer|upgraded)\b)",
    re.I,
)
_MEASURE_AFTER = re.compile(
    r"\s*(?:%|(?:per|times|x|ms|s|secs?|seconds?|mins?|minutes?|h|hours?|days?|weeks?|months?|years?"
    r"|kb|mb|gb|k|thousand|million)\b)",
    re.I,
)


def _is_current_version(text: str, match: re.Match[str], name: str) -> bool:
    """False for "migrated from React 17", "Flask 1.1 was replaced", "requests 2.5 per second"."""
    if name.lower() in _WORDLIKE and "." not in match.group("version"):
        return False
    before = re.split(r"[.!?;]\s|\n\s*\n", text[max(0, match.start() - 60) : match.start()])[-1]
    return not (
        _PAST_BEFORE.search(before)
        or _PAST_AFTER.match(text, match.end())
        or _MEASURE_AFTER.match(text, match.end())
    )


def _contradicts(stated: str, fact: ObservedFact, *, at_least: bool) -> bool:
    match = re.fullmatch(r"(===|==|\^|~=?|>=)?\s*v?(\d+(?:\.\d+)*)", fact.version_spec.strip())
    if match is None:
        return False
    # The go line of go.mod is the oldest version that works, not the one in use.
    unmarked = ">=" if fact.kind is FactKind.RUNTIME and fact.name == "Go" else "=="
    operator, declared_text = match.group(1) or unmarked, match.group(2)
    said = tuple(int(n) for n in stated.split("."))
    declared = tuple(int(n) for n in declared_text.split("."))
    if operator == ">=":
        return said < declared[: len(said)]
    if operator in ("==", "==="):
        n = len(declared)
    elif operator == "~=":
        # ~=2.1 means 2.1 or a later 2.x; ~=2.1.3 means 2.1.3 or a later 2.1.x
        n = max(len(declared) - 1, 1)
        if not at_least and len(said) >= len(declared) and said[: len(declared)] < declared:
            return True
    else:
        n = 1 if operator == "^" and declared[0] > 0 else 2
    n = min(n, len(said), len(declared))
    return declared[:n] < said[:n] if at_least else said[:n] != declared[:n]
