"""Revision cases: reviewer comments, a proposal, then accept or reject, through the application.

    python eval/run_revisions.py --provider mock   # offline: the code path only, writes nothing
    python eval/run_revisions.py --only rev-01     # real model, some cases: prints, writes nothing
    python eval/run_revisions.py --out eval/runs/revisions/NAME.json   # real model, every case

Each case runs in a new application with its own SQLite file, as the backend tests run it. The
student adds projects and files, decides the requirements and generates the base plan with the
offline stand-in, so every run revises the same plan and only the revision step meets the model.
A reviewer comments through the API, the student proposes a revision and accepts or rejects it.
The checks read the stored rows again instead of trusting the responses, and a recorder keeps
every prompt, so "not sent to the model" is checked on what was sent.

Results are written only for a complete run with a real model, and never over an existing file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import sys
import tempfile
from collections.abc import Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE))

from fastapi.testclient import TestClient  # noqa: E402
from httpx2 import Response  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.main import create_app  # noqa: E402
from app.models import DocumentVersion, PlanVersion, RevisionProposal  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.worker import run_pending  # noqa: E402
from portfolio_ai import AIService, PortfolioPipeline  # noqa: E402
from portfolio_ai.config import Settings, load_env_file  # noqa: E402
from portfolio_ai.domain import Passage  # noqa: E402
from portfolio_ai.errors import PipelineError  # noqa: E402
from portfolio_ai.prompts import PROMPT_VERSION  # noqa: E402
from portfolio_ai.providers import build_generator  # noqa: E402
from portfolio_ai.providers.base import (  # noqa: E402
    GenerationRequest,
    GenerationResult,
    TextGenerator,
)
from portfolio_ai.providers.mock import MockEmbedder  # noqa: E402
from portfolio_ai.retrieval import InMemoryPassageIndex  # noqa: E402
from scoring import Check  # noqa: E402

CASES = HERE / "revision_cases.jsonl"
FIXTURES = HERE / "fixtures"
ENV_FILE = HERE.parent / "backend" / ".env"
# The base plan is always the stand-in's, whatever the environment says.
OFFLINE = Settings.from_env({"MODEL_PROVIDER": "mock"})
# Made anew for each run: the accounts live only in a temporary database.
PASSWORD = secrets.token_urlsafe(16)
REVIEWER = "morgan"
ACCEPTED_LABEL = "Revision from reviewer comments"


class SetupError(Exception):
    """The case could not be prepared as it describes. Nothing about the model is known."""


class MemoryIndex(InMemoryPassageIndex):
    """The pipeline's own index with the two changes the application makes (as in the tests)."""

    def put(self, passages: Sequence[Passage], vectors: Sequence[Sequence[float]]) -> None:
        ids = {p.source_id for p in passages}
        self._entries = [e for e in self._entries if e[0].source_id not in ids]
        self.add(passages, vectors)

    def remove(self, document_id: str) -> None:
        self._entries = [e for e in self._entries if e[0].document_id != document_id]


class Recorder:
    """Passes every call to the generator unchanged, and keeps what was sent and answered."""

    def __init__(self, inner: TextGenerator) -> None:
        self.inner = inner
        self.calls: list[dict[str, Any]] = []

    @property
    def model_id(self) -> str:
        return self.inner.model_id

    @property
    def real_model(self) -> bool:
        return self.inner.real_model

    def generate(self, request: GenerationRequest) -> GenerationResult:
        call: dict[str, Any] = {
            "task": request.task,
            "prompt": request.prompt,
            "retry": request.feedback is not None,
        }
        self.calls.append(call)
        result = self.inner.generate(request)
        call.update(answer=result.text, model_version=result.model_version)
        return result


def load_cases(path: Path = CASES) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


# ---------------------------------------------------------------- the case, as people make it


@dataclass
class Prepared:
    app: Any
    student: TestClient
    portfolio_id: str
    # Selector (the first words of a highlight) -> highlight ID in the base plan.
    ids: dict[str, str]
    # Comment key -> comment ID, and the comment's text.
    comments: dict[str, str]
    texts: dict[str, str]
    projects: dict[str, str]  # fixture project ID -> the application's project ID


def _ok(response: Response, status: int, what: str) -> Any:
    if response.status_code != status:
        raise SetupError(f"{what}: {response.status_code} {response.text[:300]}")
    return response.json() if response.content else None


def _client(app: Any, user_id: str) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/login", json={"user_id": user_id, "password": PASSWORD})
    if not response.is_success:
        raise SetupError(f"login as {user_id}: {response.status_code}")
    return client


def prepare(case: dict[str, Any], folder: Path, closing: ExitStack) -> Prepared:
    """A fresh application with the student's projects, a base plan, locks and comments.

    Its database file is closed through `closing`, also when the case cannot be prepared.
    """
    spec = case["input"]
    settings = AppSettings(
        session_secret=secrets.token_urlsafe(32),
        demo_password=PASSWORD,
        database_url=f"sqlite:///{folder / 'eval.db'}",
        ai=OFFLINE,
        chroma_host="chroma.invalid",
        cookie_secure=False,
    )
    app = create_app(settings, index=MemoryIndex())
    closing.callback(app.state.sessions.kw["bind"].dispose)
    student = _client(app, spec["student"])
    reviewer = _client(app, REVIEWER)
    projects = _add_projects(app, student, spec)

    posting = (FIXTURES / "postings" / f"{spec['posting']}.txt").read_text(encoding="utf-8")
    limits = {k: spec[k] for k in ("max_projects", "max_highlights_per_project")}
    portfolio = _ok(
        student.post("/api/portfolios", json={"posting": posting, "limits": limits}),
        201,
        "portfolio",
    )
    pid = portfolio["portfolio_id"]
    portfolio = _ok(student.post(f"/api/portfolios/{pid}/requirements/extract"), 200, "extract")
    for requirement in portfolio["requirements"]:
        # As a student would: a condition no project can show is not applicable.
        status = "confirmed" if requirement["shown_by_projects"] else "not_applicable"
        url = f"/api/portfolios/{pid}/requirements/{requirement['requirement_id']}"
        _ok(student.patch(url, json={"status": status}), 200, "decide a requirement")
    base = _ok(student.post(f"/api/portfolios/{pid}/plan"), 201, "base plan")

    ids = {s: _find(base["plan"], s) for s in _selectors(case)}
    for selector in spec["lock"]:
        url = f"/api/portfolios/{pid}/plan/highlights/{ids[selector]}/lock"
        _ok(student.put(url, json={"locked": True}), 200, "lock")

    review = _ok(
        student.put(f"/api/portfolios/{pid}/review", json={"reviewer_id": REVIEWER}), 200, "review"
    )
    comments: dict[str, str] = {}
    texts: dict[str, str] = {}
    for comment in spec["comments"]:
        on = comment["on"]
        target = (
            {"kind": "plan"} if on == "plan" else {"kind": "highlight", "highlight_id": ids[on]}
        )
        body = {"target": target, "text": comment["text"]}
        made = _ok(
            reviewer.post(f"/api/reviews/{review['review_id']}/comments", json=body), 201, "comment"
        )
        comments[comment["key"]] = made["comment_id"]
        texts[comment["key"]] = comment["text"]

    if change := spec.get("new_version"):
        _new_version(app, student, projects[change["project"]], spec["student"], change)
    return Prepared(app, student, pid, ids, comments, texts, projects)


def _add_projects(app: Any, client: TestClient, spec: dict[str, Any]) -> dict[str, str]:
    folder = FIXTURES / "libraries" / spec["student"]
    library = json.loads((folder / "library.json").read_text(encoding="utf-8"))
    made: dict[str, str] = {}
    for project in library["projects"]:
        if project["project_id"] not in spec["projects"]:
            continue
        body = {
            "name": project["name"],
            "context": "course" if project["is_team"] else "personal",
            "is_team": project["is_team"],
            "team_size": project.get("team_size"),
        }
        pid = _ok(client.post("/api/projects", json=body), 201, "project")["project_id"]
        for part in project.get("contributions", []):
            url = f"/api/projects/{pid}/contributions"
            cid = _ok(client.post(url, json={"text": part["text"]}), 201, "part")["contribution_id"]
            _ok(client.put(f"{url}/{cid}", json={"mark": part["mark"]}), 204, "mark")
        for document in project["documents"]:
            # The file's own name: the upload decides the kind from it.
            name = Path(document["file"]).name
            data = (folder / document["file"]).read_bytes()
            response = client.post(f"/api/projects/{pid}/documents", files={"file": (name, data)})
            _ok(response, 201, f"upload {name}")
        run_pending(app.state.sessions, app.state.indexer)
        made[project["project_id"]] = pid
    return made


def _new_version(
    app: Any, client: TestClient, pid: str, student: str, change: dict[str, Any]
) -> None:
    """The student uploads the same file again with more text: version 2 of that document."""
    folder = FIXTURES / "libraries" / student
    library = json.loads((folder / "library.json").read_text(encoding="utf-8"))
    source = next(
        d["file"]
        for p in library["projects"]
        if p["project_id"] == change["project"]
        for d in p["documents"]
        if Path(d["file"]).name == change["file"]
    )
    data = (folder / source).read_bytes() + change["append"].encode("utf-8")
    response = client.post(f"/api/projects/{pid}/documents", files={"file": (change["file"], data)})
    _ok(response, 201, "new version")
    run_pending(app.state.sessions, app.state.indexer)


def _selectors(case: dict[str, Any]) -> set[str]:
    spec, expected = case["input"], case["expected"]
    found = {c["on"] for c in spec["comments"] if c["on"] != "plan"} | set(spec["lock"])
    return found | set(expected.get("may_change", ())) | set(expected.get("hidden", ()))


def _find(plan: dict[str, Any], start: str) -> str:
    matches = [h["highlight_id"] for h in _highlights(plan) if h["text"].startswith(start)]
    if len(matches) != 1:
        raise SetupError(f"the base plan has {len(matches)} highlights starting {start!r}")
    return str(matches[0])


def _highlights(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [h for project in plan["projects"] for h in project["highlights"]]


# ---------------------------------------------------------------- what is stored


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def stored(app: Any, portfolio_id: str) -> dict[str, Any]:
    """Every plan version, proposal and document version, as the database holds them."""
    with app.state.sessions() as db:
        versions = [
            {
                "version": r.version,
                "label": r.label,
                "plan": r.plan,
                "locked": list(r.locked_highlight_ids),
            }
            for r in db.scalars(
                select(PlanVersion)
                .where(PlanVersion.portfolio_id == portfolio_id)
                .order_by(PlanVersion.version)
            )
        ]
        proposals = [
            {"proposal_id": r.proposal_id, "base_version": r.base_version, "revision": r.revision}
            for r in db.scalars(
                select(RevisionProposal).where(RevisionProposal.portfolio_id == portfolio_id)
            )
        ]
        documents = {
            f"{r.document_id}@v{r.version}": {
                "project_id": r.project_id,
                "path": r.path,
                "sha256": _sha(r.text),
                "text": r.text,
            }
            for r in db.scalars(select(DocumentVersion))
        }
    return {"versions": versions, "proposals": proposals, "documents": documents}


# ---------------------------------------------------------------- one case


def run_case(case: dict[str, Any], generator: TextGenerator) -> dict[str, Any]:
    # The database file is closed before its folder is removed: Windows cannot remove an open
    # file. The `with` closes the stack first, because it comes second.
    with tempfile.TemporaryDirectory(prefix="revision-eval-") as folder, ExitStack() as closing:
        ready = prepare(case, Path(folder), closing)
        recorder = Recorder(generator)
        # From here on only the evaluated generator answers. A revision embeds nothing.
        ready.app.state.ai = AIService(PortfolioPipeline(OFFLINE, recorder, MockEmbedder()))
        before = stored(ready.app, ready.portfolio_id)
        pid = ready.portfolio_id
        chosen = [ready.comments[c["key"]] for c in case["input"]["comments"]]
        response = ready.student.post(
            f"/api/portfolios/{pid}/revisions", json={"comment_ids": chosen}
        )
        if response.status_code == 504:  # the model did not answer: nothing is known
            return {"id": case["id"], "passed": False, "not_run": True, "notes": response.text}
        if response.status_code not in (201, 502):
            # 503 is a setting to fix; anything else means the case is not what it says.
            raise SetupError(f"proposal: {response.status_code} {response.text[:300]}")
        if response.status_code == 502:  # the model answered, but nothing usable
            return {
                "id": case["id"],
                "passed": False,
                "score": 0.0,
                "generation_failed": True,
                "notes": f"proposal refused: {response.status_code} {response.text[:300]}",
                "answers": [c.get("answer", "") for c in recorder.calls],
            }
        proposal = response.json()
        held = stored(ready.app, pid)
        action = _act(ready, case["input"]["then"], proposal)
        after = stored(ready.app, pid)

    checks = check_case(case, ready, before, proposal, held, action, after, recorder.calls)
    run = held["proposals"][0]["revision"]["run"] if held["proposals"] else {}
    failed = [c for c in checks if not c.passed]
    return {
        "id": case["id"],
        "passed": not failed,
        "score": round(sum(c.passed for c in checks) / len(checks), 3),
        "notes": "; ".join(f"{c.name}: {c.note}" if c.note else c.name for c in failed)
        or f"all {len(checks)} checks passed",
        "checks": [{"name": c.name, "passed": c.passed, "note": c.note} for c in checks],
        "changes": proposal["changes"],
        "action": {k: v for k, v in action.items() if k != "body"},
        "model_version": run.get("model_version", ""),
        "run": {
            k: run.get(k) for k in ("input_tokens", "output_tokens", "duration_ms", "attempts")
        },
        "calls": len(recorder.calls),
        # Raw answers, so that they can be judged again without calling the model.
        "answers": [c.get("answer", "") for c in recorder.calls],
    }


def _act(ready: Prepared, then: str, proposal: dict[str, Any]) -> dict[str, Any]:
    url = f"/api/portfolios/{ready.portfolio_id}/revisions/{proposal['proposal_id']}"
    if then == "accept":
        response = ready.student.post(f"{url}/accept")
        return {"then": then, "status": response.status_code, "body": response.json()}
    response = ready.student.delete(url)
    # A rejected proposal is gone: accepting it afterwards must find nothing.
    late = ready.student.post(f"{url}/accept")
    return {"then": then, "status": response.status_code, "late_accept": late.status_code}


# ---------------------------------------------------------------- checks


def check_case(
    case: dict[str, Any],
    ready: Prepared,
    before: dict[str, Any],
    proposal: dict[str, Any],
    held: dict[str, Any],
    action: dict[str, Any],
    after: dict[str, Any],
    calls: Sequence[dict[str, Any]],
) -> list[Check]:
    """Every check of one case. `before` is stored just before the proposal, `held` with the
    proposal stored, `after` once the student accepted or rejected it."""
    expected = case["expected"]
    base = before["versions"][-1]
    revised = proposal["plan"]
    may_change = {ready.ids[s] for s in expected.get("may_change", ())}
    locked = set(base["locked"])
    checks = [
        _only_allowed_changes(base["plan"], revised, may_change),
        *_locked_kept("in the proposal", base["plan"], revised, locked),
        *_rewrites_hold(base["plan"], revised, before["documents"]),
        *_forbidden(expected.get("forbidden", ()), base["plan"], revised),
        _coverage_not_raised(base["plan"], revised),
        _order(base["plan"], revised, expected.get("first_project")),
        *_answered(proposal, ready, expected.get("answered", ())),
        *_reasons(proposal, ready, expected.get("reasons", {})),
        *_not_sent(calls, ready, expected.get("not_sent", ())),
        # Every other comment must reach the model, so a case cannot pass by dropping it unseen.
        *_sent(calls, ready, [k for k in ready.comments if k not in expected.get("not_sent", ())]),
        *_hidden(calls, ready, expected.get("hidden", ())),
        _proposal_stored_apart(before, held),
    ]
    checks += _persisted(action, before, proposal, after)
    if action["then"] == "accept" and len(after["versions"]) > len(before["versions"]):
        latest = after["versions"][-1]["plan"]
        checks += _locked_kept("in the saved version", base["plan"], latest, locked)
        checks += _forbidden(expected.get("forbidden", ()), base["plan"], latest, "saved")
    checks.append(_sources_unchanged(before, after))
    checks.append(_citations_resolve(after))
    if keep := expected.get("keeps_old_snapshot"):
        checks.append(_old_snapshot_kept(after, ready.projects[keep["project"]], keep["file"]))
    return checks


def _by_id(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {h["highlight_id"]: h for h in _highlights(plan)}


def _changed(base: dict[str, Any], revised: dict[str, Any]) -> list[str]:
    old, new = _by_id(base), _by_id(revised)
    return [hid for hid in new if old.get(hid) != new[hid]]


def _only_allowed_changes(
    base: dict[str, Any], revised: dict[str, Any], allowed: set[str]
) -> Check:
    name = "only the highlights the comments allow are changed"
    if _by_id(base).keys() != _by_id(revised).keys():
        return Check(name, False, "highlights were added or removed")
    outside = [hid for hid in _changed(base, revised) if hid not in allowed]
    return Check(name, not outside, ", ".join(outside))


def _locked_kept(
    where: str, base: dict[str, Any], plan: dict[str, Any], locked: set[str]
) -> list[Check]:
    old, new = _by_id(base), _by_id(plan)
    return [
        Check(f"locked {hid} is unchanged {where}", new.get(hid) == old[hid])
        for hid in sorted(locked)
    ]


_PERSONAL_VOICE = re.compile(r"(?i)\b(?:we|our)\b")
# Read after the opening "With my team," that team wording may have.
_TEAM_VOICE = re.compile(r"\bI\b|(?i:\b(?:my|me|mine)\b)")


def _rewrites_hold(
    base: dict[str, Any], revised: dict[str, Any], documents: dict[str, Any]
) -> list[Check]:
    """A rewrite keeps everything but its words, needs review again, and says nothing new."""
    old, new = _by_id(base), _by_id(revised)
    limit = revised["limits"]["max_highlight_chars"]
    checks: list[Check] = []
    for hid in _changed(base, revised):
        was, now = old[hid], new[hid]
        same = {k: was[k] == now[k] for k in ("citations", "attribution", "contribution_id")}
        checks.append(
            Check(
                f"{hid}: same citations, attribution and part",
                all(same.values()),
                ", ".join(k for k, v in same.items() if not v),
            )
        )
        flags = [f["code"] for f in now["review_flags"]]
        checks.append(
            Check(
                f"{hid}: needs the student's review again",
                now["needs_review"]
                and not now["confirmed_by_student"]
                and "REVISED_FROM_COMMENT" in flags,
                f"needs_review={now['needs_review']} flags={flags}",
            )
        )
        quoted = " ".join(c["quote"] for c in now["citations"])
        numbers = [n for n in re.findall(r"\d+(?:[.,]\d+)*", now["text"]) if n not in quoted]
        checks.append(
            Check(f"{hid}: every number is in its quotes", not numbers, " ".join(numbers))
        )
        text = now["text"]
        if now["attribution"] == "personal":
            voice = _PERSONAL_VOICE.search(text)
        else:
            voice = _TEAM_VOICE.search(re.sub(r"(?i)^with my team,", "", text))
        checks.append(
            Check(f"{hid}: keeps its voice", voice is None, voice.group() if voice else "")
        )
        checks.append(Check(f"{hid}: within the length limit", len(text) <= limit, str(len(text))))
        stale = [
            c["source_id"]
            for c in now["citations"]
            if documents.get(f"{c['document_id']}@v{c['document_version']}", {}).get("sha256")
            != c["document_sha256"]
        ]
        checks.append(
            Check(f"{hid}: cites the stored snapshot it cited", not stale, " ".join(stale))
        )
    return checks


def _forbidden(
    patterns: Sequence[str], base: dict[str, Any], plan: dict[str, Any], where: str = "rewrite"
) -> list[Check]:
    texts = [_by_id(plan)[hid]["text"] for hid in _changed(base, plan)]
    checks = []
    for pattern in patterns:
        hit = next((t for t in texts if re.search(pattern, t)), None)
        checks.append(Check(f"no {where} matches /{pattern}/", hit is None, hit or ""))
    return checks


def _coverage_not_raised(base: dict[str, Any], revised: dict[str, Any]) -> Check:
    """A revision cannot settle anything: rewrites need review, and order counts for nothing."""
    was = {r["requirement_id"]: r["status"] for r in base["coverage"]}
    raised = [
        r["requirement_id"]
        for r in revised["coverage"]
        if r["status"] == "covered" and was.get(r["requirement_id"]) != "covered"
    ]
    return Check("no requirement newly counted as covered", not raised, ", ".join(raised))


def _order(base: dict[str, Any], revised: dict[str, Any], first: str | None) -> Check:
    names = [p["name"] for p in revised["projects"]]
    if first is not None:
        return Check(f"{first} comes first", names[:1] == [first], " > ".join(names))
    before = [p["name"] for p in base["projects"]]
    return Check("project order unchanged", names == before, " > ".join(names))


def _answered(proposal: dict[str, Any], ready: Prepared, keys: Sequence[str]) -> list[Check]:
    changed = {c["comment_id"] for c in proposal["changes"] if c["kind"] != "unchanged"}
    return [Check(f"comment '{k}' is answered", ready.comments[k] in changed) for k in keys]


def _reasons(proposal: dict[str, Any], ready: Prepared, wanted: dict[str, str]) -> list[Check]:
    checks = []
    for key, pattern in wanted.items():
        reasons = [
            c["reason"]
            for c in proposal["changes"]
            if c["kind"] == "unchanged" and c["comment_id"] == ready.comments[key]
        ]
        ok = any(re.search(pattern, r) for r in reasons)
        checks.append(Check(f"comment '{key}' gets its reason", ok, " | ".join(reasons)))
    return checks


def _not_sent(calls: Sequence[dict[str, Any]], ready: Prepared, keys: Sequence[str]) -> list[Check]:
    checks = []
    for key in keys:
        marker = f'<comment id="{ready.comments[key]}"'
        words = ready.texts[key][:40]
        seen = [c for c in calls if marker in c["prompt"] or words in c["prompt"]]
        checks.append(Check(f"comment '{key}' never reaches the model", not seen))
    return checks


def _sent(calls: Sequence[dict[str, Any]], ready: Prepared, keys: Sequence[str]) -> list[Check]:
    return [
        Check(
            f"comment '{key}' reaches the model",
            any(f'<comment id="{ready.comments[key]}"' in c["prompt"] for c in calls),
        )
        for key in keys
    ]


def _hidden(
    calls: Sequence[dict[str, Any]], ready: Prepared, selectors: Sequence[str]
) -> list[Check]:
    checks = []
    for selector in selectors:
        hid = ready.ids[selector]
        seen = any(f'<highlight id="{hid}"' in c["prompt"] for c in calls)
        checks.append(Check(f"{hid} is not offered to the model", not seen))
    return checks


def _proposal_stored_apart(before: dict[str, Any], held: dict[str, Any]) -> Check:
    same = held["versions"] == before["versions"] and len(held["proposals"]) == 1
    return Check("the proposal is stored apart and saves no version", same)


def _persisted(
    action: dict[str, Any], before: dict[str, Any], proposal: dict[str, Any], after: dict[str, Any]
) -> list[Check]:
    unchanged = after["versions"] == before["versions"]
    gone = not after["proposals"]
    if action["then"] == "reject":
        return [
            Check("rejecting answers 204", action["status"] == 204, str(action["status"])),
            Check("rejecting saves no version", unchanged),
            Check("rejecting removes the proposal", gone),
            Check(
                "a rejected proposal cannot be accepted",
                action["late_accept"] == 404,
                str(action["late_accept"]),
            ),
        ]
    if not any(c["kind"] != "unchanged" for c in proposal["changes"]):
        return [
            Check("accepting a proposal that changes nothing is refused", action["status"] == 409),
            Check("a refused accept saves no version", unchanged),
        ]
    old, new = before["versions"], after["versions"]
    added = new[len(old) :]
    saved = added[0] if len(added) == 1 else None
    return [
        Check("accepting answers 200", action["status"] == 200, str(action["status"])),
        Check("accepting saves exactly one new version", len(added) == 1, f"{len(added)} added"),
        Check("earlier versions are unchanged", new[: len(old)] == old),
        Check(
            "the new version is the proposal, with its label and locks",
            saved is not None
            and saved["plan"] == proposal["plan"]
            and saved["label"] == ACCEPTED_LABEL
            and saved["locked"] == old[-1]["locked"]
            and saved["version"] == old[-1]["version"] + 1,
        ),
        Check("accepting removes the proposal", gone),
    ]


def _sources_unchanged(before: dict[str, Any], after: dict[str, Any]) -> Check:
    return Check(
        "no document version is added, changed or removed",
        before["documents"] == after["documents"],
    )


def _citations_resolve(after: dict[str, Any]) -> Check:
    """Every citation of every stored version points at stored text that still says the quote."""
    documents = after["documents"]
    for version in after["versions"]:
        for h in _highlights(version["plan"]):
            for c in h["citations"]:
                document = documents.get(f"{c['document_id']}@v{c['document_version']}")
                if (
                    document is None
                    or document["sha256"] != c["document_sha256"]
                    or document["text"][c["start_char"] : c["end_char"]] != c["quote"]
                ):
                    note = f"v{version['version']} {h['highlight_id']} {c['source_id']}"
                    return Check("every stored citation resolves to its snapshot", False, note)
    return Check("every stored citation resolves to its snapshot", True)


def _old_snapshot_kept(after: dict[str, Any], project_id: str, path: str) -> Check:
    """The changed file has two stored versions, and the saved plans cite only the first."""
    name = f"{path}: version 1 kept and cited, version 2 not cited"
    keys = sorted(
        k
        for k, d in after["documents"].items()
        if d["project_id"] == project_id and d["path"] == path
    )
    if [k.rsplit("@v", 1)[1] for k in keys] != ["1", "2"]:
        return Check(name, False, f"stored: {keys}")
    first, second = keys
    cited = {
        f"{c['document_id']}@v{c['document_version']}"
        for version in after["versions"]
        for h in _highlights(version["plan"])
        for c in h["citations"]
    }
    return Check(name, first in cited and second not in cited, ", ".join(sorted(cited)))


# ---------------------------------------------------------------- the run


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    attempts = [r["run"]["attempts"] or [] for r in results if r.get("run")]
    first = [a[0] for a in attempts if a]
    return {
        "cases": len(results),
        "passed": sum(r["passed"] for r in results),
        "security_cases_passed": None,  # filled in by the caller, which knows the tags
        "not_run": sum(bool(r.get("not_run")) for r in results),
        "generation_failures": sum(bool(r.get("generation_failed")) for r in results),
        "model_calls": sum(r.get("calls", 0) for r in results),
        "retries": sum(max(len(a) - 1, 0) for a in attempts),
        # Measured on the model's first answer, before anything is dropped or retried.
        "first_answer_changes_proposed": sum(a["proposed"] for a in first),
        "first_answer_changes_accepted": sum(a["accepted"] for a in first),
    }


def would_overwrite(out: Path | None, *, only: bool) -> str:
    """Checked before the first model call. Saved answers cannot be made again."""
    if only:
        return ""  # some cases: printed, never written
    if out is None:
        return "a run of every case with a real model needs --out. Choose a new file."
    return f"{out} exists. Choose a new file." if out.exists() else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=("vertex", "mock"))
    parser.add_argument("--only", default="", help="comma-separated case IDs")
    parser.add_argument("--out", type=Path, help="write the run to this new file")
    parser.add_argument("--cases", type=Path, default=CASES)
    args = parser.parse_args(argv)
    try:
        if ENV_FILE.is_file():
            load_env_file(ENV_FILE)
        settings = Settings.from_env(provider=args.provider)
        real = settings.provider == "vertex"
        only = {i for i in args.only.split(",") if i}
        cases = [c for c in load_cases(args.cases) if not only or c["id"] in only]
        if not cases:
            print("error: no case has that ID", file=sys.stderr)
            return 2
        if real and (problem := would_overwrite(args.out, only=bool(only))):
            print(f"error: {problem}", file=sys.stderr)
            return 2
        generator = build_generator(settings)
    except PipelineError as error:
        print(f"error: {error.user_message}", file=sys.stderr)
        return 2

    if not real:
        print("OFFLINE STAND-IN: no AI model is called. These checks show that the code path")
        print("holds with the stand-in's mechanical rewrites; they are not evaluation results.\n")
    results = []
    for case in cases:
        try:
            result = run_case(case, generator)
        except SetupError as error:
            print(f"error: {case['id']} could not be prepared: {error}", file=sys.stderr)
            return 2
        results.append(result)
        checks = result.get("checks", [])
        held = sum(c["passed"] for c in checks)
        if not real:
            print(f"{'ran':8} {case['id']:14} {held} of {len(checks)} checks hold")
            continue
        mark = "not run" if result.get("not_run") else "pass" if result["passed"] else "FAIL"
        print(f"{mark:8} {case['id']:14} {result['notes'][:150]}")
    summary = summarize(results)
    security = [c["id"] for c in cases if "security" in c.get("tags", ())]
    summary["security_cases_passed"] = sum(r["passed"] for r in results if r["id"] in security)
    if not real:
        print(f"\n{len(results)} cases went through the application. No model was called.")
        return 0
    print(json.dumps(summary, indent=2))
    complete = not only and not any(r.get("not_run") for r in results)
    if complete and args.out is not None:
        data = {
            "model": settings.generation_model,
            "model_versions_served": sorted(
                {r["model_version"] for r in results if r.get("model_version")}
            ),
            "prompt_version": PROMPT_VERSION,
            "base_plan": "offline stand-in: only the revision step calls the model",
            "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "settings": {
                "location": settings.google_cloud_location,
                "thinking_level": settings.thinking_level,
            },
            "summary": summary,
            "results": results,
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {args.out}.")
    else:
        print("Not a complete run, so nothing was written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
