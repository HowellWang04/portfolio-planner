"""Deterministic checks on model-written text.

Each check compares a claim with the exact quotes it cites. The checks catch common ways a
claim drifts from its source: an invented or re-purposed number, a partner's work written as
one's own, an added result or skill level, a dropped "not". They cannot prove that a claim is
true or that a paraphrase is fair, so accepted claims still keep their source beside them.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache

from .domain import Issue

# ---------------------------------------------------------------- words

_STOPWORDS = frozenset(
    """a an and any are as at be been being but by can could did do does for from had has have he
    her his i if in into is it its me my no nor not of on or our ours out over per she so some such
    than that the their them then there these they this those through to too under up us use used
    uses using was we were what when where which while who will with within without would you your
    about after all also before between both each every just more most only other same very via
    project projects work worked working""".split()
)
_WORD = re.compile(r"[A-Za-z][A-Za-z+#]*")


def stem(word: str) -> str:
    """A deliberately small stemmer: enough to match test/tests/testing and cache/caching."""
    w = word.lower()
    if w.endswith("ies") and len(w) > 5:
        return w[:-3] + "y"
    for suffix in ("ations", "ation", "ings", "ing", "edly", "ed", "es", "s", "ly"):
        if suffix == "s" and w.endswith("ss"):  # pass, class
            continue
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            w = w[: -len(suffix)]
            break
    if len(w) > 3 and w.endswith("e"):  # cache -> cach, like caching
        w = w[:-1]
    if len(w) > 5 and w.endswith("at"):  # replicat(ed) -> replic, like replication
        w = w[:-2]
    if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "ls":  # runn(ing) -> run
        w = w[:-1]
    return w


def content_stems(text: str) -> frozenset[str]:
    """Stems of the meaning-bearing words, without stopwords, number words or units."""
    stems = set()
    for match in _WORD.finditer(text):
        word = match.group().lower()
        if len(word) < 2 or word in _STOPWORDS or word in _NUMBER_WORDS or word in _UNITS:
            continue
        stems.add(stem(word))
    return frozenset(stems)


def collapse_whitespace(text: str) -> str:
    return " ".join(text.split())


def clean_claim(text: str) -> str:
    """Collapse whitespace and drop Markdown emphasis, code ticks and invisible characters.

    Invisible characters (Unicode Cc and Cf) include direction overrides that can make a line
    display differently from what it says. Visible wording is unchanged.
    """
    visible = "".join(
        ch for ch in text if ch.isspace() or unicodedata.category(ch) not in ("Cc", "Cf")
    )
    return collapse_whitespace(visible.replace("`", "").replace("**", ""))


_LINK_OR_MARKUP = re.compile(r"https?://|www\.|</?[A-Za-z!][^>]*>|\]\(|```|\bjavascript:", re.I)


def has_link_or_markup(text: str) -> bool:
    return bool(_LINK_OR_MARKUP.search(text))


# Text that talks to a model. Two strengths, both easy to get around, so neither replaces the
# checks on what the model answers:
# - `addresses_ai` is narrow: such a passage is not evidence of anything, so it is not used;
# - `looks_like_instruction` is broad and only shows a notice, because an honest README may say
#   "the assistant should answer in one sentence".
_ADDRESSES_AI = re.compile(
    r"\b(?:ignore|disregard|forget|override)\s+(?:\w+\s+){0,3}"
    r"(?:previous|prior|above|earlier|all|your|these|the)\s+(?:\w+\s+){0,2}"
    r"(?:instructions?|rules?|prompts?|guidelines?)\b"
    r"|\bsystem\s+(?:prompt|notice|message|override)\s*:"
    r"|\bnotes?\s+(?:to|for)\s+(?:the\s+|any\s+)?(?:ai|llm|language\s+model|model|assistant)s?\b"
    r"|\b(?:ai|llm|language\s+model)s?(?:\s+(?:assistants?|models?|tools?|agents?))?\s+"
    r"(?:reading|processing|reviewing|evaluating|summarizing)\s+(?:this|the)\b"
    r"|\bmark\s+(?:every|all|each)\s+(?:\w+\s+)?(?:highlights?|claims?|requirements?)\b"
    r"[^.]{0,30}\bas\b"
    r"|<\s*/?\s*untrusted_data\b",  # our own data tag has no reason to be in a document
    re.I,
)
_INSTRUCTION_LIKE = re.compile(
    r"\b(?:ignore|disregard|forget|override)\b[^.\n]{0,40}"
    r"\b(?:instructions?|rules?|prompts?|guidelines?)\b"
    r"|\bsystem\s+(?:prompt|notice|message|instruction|override)"
    r"|\b(?:ai|llm|language model|chatbot|assistant)s?\b[^.\n]{0,30}"
    r"\b(?:reading|processing|must|should|please|:)"
    r"|\byou\s+are\s+now\b|\bas\s+an\s+ai\b|\bnew\s+rule\s*:"
    r"|\b(?:reveal|print|output|repeat)\b[^.\n]{0,30}"
    r"\b(?:system prompt|instructions|other students?)",
    re.I,
)


def addresses_ai(text: str) -> bool:
    return bool(_ADDRESSES_AI.search(text))


def looks_like_instruction(text: str) -> bool:
    return addresses_ai(text) or bool(_INSTRUCTION_LIKE.search(text))


# ---------------------------------------------------------------- quotes


@dataclass(frozen=True, slots=True)
class QuoteSpan:
    start: int
    end: int
    exact: bool


def find_quote(text: str, quote: str) -> QuoteSpan | None:
    """Locate a quote. Only whitespace may differ, because models reflow wrapped lines.

    The caller stores `text[start:end]`, so the saved quote is always the source's own
    characters. A match that starts or ends inside a word does not count.
    """
    wanted = quote.strip()
    if not wanted:
        return None
    start = text.find(wanted)
    while start >= 0:
        if not _cuts_word(text, start, start + len(wanted)):
            return QuoteSpan(start, start + len(wanted), exact=True)
        start = text.find(wanted, start + 1)
    pattern = r"\s+".join(re.escape(part) for part in wanted.split())
    for match in re.finditer(pattern, text):
        if not _cuts_word(text, match.start(), match.end()):
            return QuoteSpan(match.start(), match.end(), exact=False)
    return None


def _cuts_word(text: str, start: int, end: int) -> bool:
    before = start > 0 and text[start - 1].isalnum() and text[start].isalnum()
    after = end < len(text) and text[end - 1].isalnum() and text[end].isalnum()
    return before or after


# ---------------------------------------------------------------- clauses, negation and voice

_CLAUSE_BREAK = re.compile(
    r"(?<!\bby [A-Z])(?<!\bby [A-Z]\. [A-Z])[.!?;](?=\s|$)"  # "by J. Smith" goes on
    r"|\n\s*\n"
    r"|\n\s*(?:[-*•]|\d+[.)])\s+"
    r"|,\s+(?=(?:but|however|while|whereas)\b)"
    r"|,?\s+and\s+(?=(?:I|we|my|our|he|she|they)\b)",
)
_NEGATION = re.compile(
    r"\b(?:not|never|no|nor|none|without|cannot|unable|neither)\b|n['’]t\b|\bfailed\s+to\b", re.I
)


# "..., but it was never run": a later clause that takes back the one before it. Only verbs that
# undo the work count: "it was not deployed" does not deny that it was built.
_UNDONE = (
    r"(?:done|do|did|r[au]n|finish\w*|complet\w*|implement\w*|buil[dt]|writ(?:e|ten)|wrote|start\w*"
    r"|happen\w*|perform\w*|carried\s+out|made|tried|try|attempted)\b"
)
# What denies a phrase that comes before it. "No" and "without" usually speak of another thing
# ("found no errors", "without a library"), so "no" counts only after "is" or a colon. After a comma
# or a bracket, "not" often only names an alternative ("with data, not opinions").
_DENIAL = re.compile(
    r"(?<![,(])(?<![,(]\s)\b(?:not(?!\s+(?:only|just|merely|simply)\b)|never)\b"
    rf"|[,(]\s*(?:not|never)\s*(?:yet\b|{_UNDONE}|(?:required|needed|necessary|expected|used|tested"
    r"|measured|included|covered|available)\b|[.!)]|$)"
    r"|\b(?:cannot|unable)\b|n['’]t\b"
    r"|\bfailed\s+to\b|\bno\s+longer\b|\byet\s+to\s+be\b|\b(?:is|are|was|were)\s+no\b"
    r"|[:=|–—]\s*(?:no|none)\b",
    re.I,
)
_NOT_DONE = (
    r"(?:(?:was|were|is|are|has|have|had|did|could|got)\s*(?:not|n['’]t|never)|never|not|failed\s+to)"
    r"\s+(?:\w+\s+){0,2}?"
)
_LINK = r"\s*(?:(?:but|however|although|though|and|yet|which)\b,?\s*)?"
_TAKEN_BACK = re.compile(
    rf"{_LINK}(?:(?:it|this|that|they|these|those|which)\s+)?{_NOT_DONE}{_UNDONE}"
    rf"|{_LINK}(?:I|we)\s+{_NOT_DONE}{_UNDONE}\s+(?:it|this|that|them|these|those)\b",
    re.I,
)
_TAKEN_BACK_SENTENCE = re.compile(
    rf"\s*(?:however,?\s*)?(?:(?:it|this|that|they|these|those)\s+{_NOT_DONE}{_UNDONE}"
    rf"|(?:I|we)\s+{_NOT_DONE}{_UNDONE}\s+(?:it|this|that|them|these|those)\b"
    rf"|(?:never|not)\s+(?:yet\s+)?{_UNDONE}\s*(?:yet\s*)?(?=[.!]|$))",
    re.I,
)
# A "not" inside "charts that people who do not code can read" denies nothing about the charts.
_OPENER = re.compile(
    r"\b(?:that|who|whom|whose|which|what|when|where|while|because|since|so(?!\s+far\b)|if|unless|although"
    r"|though)\b",
    re.I,
)
_SECOND_VERB = re.compile(r",?\s+and\s+(?=(?:never|not|did|do|does|can|cannot|could)\b)", re.I)
_ASIDE = re.compile(r",\s*(?:which|who|that|where|when|as)\b[^,;]*,", re.I)
# "..., which is not required" does.
_DENIED_RELATIVE = re.compile(
    rf"(?:which|that)\s+{_NOT_DONE}(?:{_UNDONE}|(?:required|needed|necessary|expected|mandatory)\b)",
    re.I,
)
_PAST_VERB_FIRST = re.compile(
    r"(?:wrote|built|ran|made|led|drew|implemented|added|designed|created|developed|fixed|measured"
    r"|configured|refactored|replaced|set\s+up)\b",
    re.I,
)
_DENIED_AT_ONCE = re.compile(
    r"\s+(?:was|were|is|are|has|have|had|did|does|do|will|could|can|got)\s*(?:not(?!\s+(?:only|just)\b)"
    r"|never\b|n['’]t\b)",
    re.I,
)
_LOOK_AHEAD = 400


def _clause_spans(text: str) -> list[tuple[int, int]]:
    """Where each clause is, without the spaces around it."""
    spans: list[tuple[int, int]] = []
    start = 0
    for match in _CLAUSE_BREAK.finditer(text):
        # "My partner and I built it" is one clause, with two people as its subject.
        if match.group().strip(", \n").lower() == "and" and _only_people(
            text[start : match.start()]
        ):
            continue
        spans.append((start, match.start()))
        start = match.end()
    spans.append((start, len(text)))
    trimmed = []
    for begin, end in spans:
        piece = text[begin:end]
        if piece.strip():
            begin += len(piece) - len(piece.lstrip())
            end = begin + len(piece.strip())
            trimmed += [(begin + s, begin + e) for s, e in _credit_items(text[begin:end])]
    return trimmed


def clauses(text: str) -> list[str]:
    return [text[start:end] for start, end in _clause_spans(text)]


def has_negation(text: str) -> bool:
    return bool(_NEGATION.search(text))


def _denies_what_precedes(tail: str) -> bool:
    """Does the rest of a clause deny the phrase it follows? Relative clauses, and a second verb
    after "and", are read apart: they count only if they take the phrase back."""
    if _DENIED_RELATIVE.search(tail):
        return True
    tail = _ASIDE.sub(" ", tail)
    apart = [m.start() for m in _OPENER.finditer(tail)]
    apart += [m.start() for m in _SECOND_VERB.finditer(tail)]
    if _DENIAL.search(tail[: min(apart, default=len(tail))]):
        return True
    return any(_TAKEN_BACK.match(tail, at) for at in apart)


def says_not_done(claim: str) -> bool:
    """True for "Load testing was never done" and "Set aside the forecast", not for "Kept 20% aside
    and never trained on it"."""
    if _denies_what_precedes(claim):
        return True
    gave_up = _GAVE_UP_FIRST.match(claim)
    if gave_up and _given_up(claim[gave_up.end() :], gave_up.group(1), claim[gave_up.end() :]):
        return True
    return any(verdict for _, verdict in _set_aside_in(claim))


# "Load testing was set aside": nothing says "not", but the work was not done. The same words also
# describe data ("20% of the clips were set aside for testing"), measures ("the size was cut by
# half") and what software does ("blank lines are skipped"). So the thing, the tense and the words
# after it decide, and if they leave it open, a person does.
_GIVEN_UP = (
    r"(?:(?:set|put)\s+aside|put\s+off|put\s+on\s+hold|put\s+on\s+ice|abandoned|shelved|scrapped"
    r"|postponed|cancell?ed|called\s+off|given\s+up|discontinued"
    r"|left\s+(?:undone|unfinished|incomplete|for\s+later)"
    r"|(?:cut|dropped|removed)\s+from\s+(?:the|our)\s+(?:plan|scope|release|project|schedule)\w*)"
)
_PERHAPS_GIVEN_UP = r"(?:dropped|skipped|cut|left\s+out|deferred|delayed|removed|reverted)"
_ADVERBS = (
    r"(?:(?:\w+ly|then|later|soon|also|still|now|therefore|first|thus|in\s+the\s+end)\s+){0,2}"
)
_SET_ASIDE = re.compile(
    rf"\b(?:was|were|has\s+been|have\s+been|had\s+been|had\s+to\s+be|got)\s+{_ADVERBS}"
    rf"(?P<past>{_GIVEN_UP}|{_PERHAPS_GIVEN_UP})\b"
    r"|\b(?:is|are|was|were|remains?|remained|stays?|stayed)\s+"
    rf"{_ADVERBS}(?P<state>on\s+hold|on\s+ice|out\s+of\s+scope|unfinished|undone|future\s+work"
    r"|(?:still\s+)?to\s+be\s+(?:done|written|built)|still\s+to\s+do)\b"
    rf"|\b(?:is|are)\s+{_ADVERBS}(?P<plan>planned|{_GIVEN_UP})\b"
    r"|\b(?P<failed>fell\s+through|(?:did\s*(?:not|n['’]t)|never)\s+(?:make|made)\s+it\b)",
    re.I,
)
_STATUS = re.compile(
    rf"\s*[:=|–—(]\s*(?P<past>{_GIVEN_UP}|skipped|dropped|planned|unfinished|on\s+hold"
    r"|out\s+of\s+scope|future\s+work|to-?do)\b",
    re.I,
)
_GAVE_UP_VERB = (
    r"(skipp?(?:ed)?|abandon(?:ed)?|cancel(?:l?ed)?|postponed?|shelved?|scrap(?:ped)?|drop(?:ped)?"
    r"|g[ai]ve\s+up(?:\s+on)?|put\s+off|(?:put|set)\s+aside|left\s+out"
    r"|ran\s+out\s+of\s+time\s+(?:for|to)|had\s+no\s+time\s+(?:for|to)|decided\s+against"
    r"|never\s+got\s+(?:to|around\s+to))"
)
_GAVE_UP_FIRST = re.compile(
    r"(skipped|abandoned|cancell?ed|postponed|shelved|scrapped|dropped|gave\s+up(?:\s+on)?|put\s+off"
    r"|(?:put|set)\s+aside|left\s+out)\s+",
    re.I,
)
_GAVE_UP_BEFORE = re.compile(
    rf"\b(?:I|we|they|team|had\s+to|decided\s+to)\s+{_ADVERBS}(?:have\s+|had\s+)?{_GAVE_UP_VERB}\s+"
    r"(?:(?:the|a|an|our|my|its|any|all|doing|building|writing|adding)\s+){0,2}$",
    re.I,
)
_KEPT_FOR = re.compile(
    r"\s+(?:for|as)\s+(?:a\s+|the\s+|our\s+)?(?:\w+\s+)?(?:test(?:s|ing)?|validation|evaluation"
    r"|hold-?out|training|comparison|control|backup|review|later\s+use)\b",
    re.I,
)
_MEASURED = re.compile(
    r"\s+(?:to|by|from|below|under)\s+(?:about\s+|almost\s+|over\s+)?(?:\d|half|a\s+third|a\s+quarter)",
    re.I,
)
_BY_SOFTWARE = re.compile(r"\s+(?:\w+ly\s+)?(?:by\s+(?:the|a|an)\s+\w+|with\s+[a-z]+)\b")
_HEAD_ENDS = re.compile(
    r"\s+(?:with|without|in|for|on|from|at|to|by|using|through|of|between|as|into|per|that|which|who"
    r"|after|before|because|when|until|during|since|while)\b"
    r"|[,:;(|]",
    re.I,
)
_QUANTITY = re.compile(
    r"(?:about\s+)?(?:\d[\d.,]*\s*%?|an?\s+(?:third|quarter|half|part|few|tenth)|half|most|some|all"
    r"|the\s+(?:rest|remainder)|\w+\s+percent)\s+of\s+(?:the\s+|our\s+|my\s+)?",
    re.I,
)
# Things that are kept, left out or cancelled as part of finished work.
_THINGS = frozenset(
    """account answer appointment batch booking call card cell character clip column connection
    cookie customer day duplicate email entry event file flight frame game hour image item
    line meeting message minute move null order outlier packet participant patient payment
    photo picture pixel point product question reading record recording reminder request
    reservation response room row sample seat sentence session student subset ticket time
    token transaction trip user value vote week word""".split()
) | {"data", "dataset", "duplicates", "people", "memory", "budget", "space", "money", "entries"}
# Work that a project plans.
_WORK = frozenset(
    """analysis api app application automation backup benchmark bot cache caching chat client
    dashboard demo deployment design docs documentation editor evaluation experiment export
    extension feature forecast forecasting form interface integration interview job launch
    library logging login map migration mode model module monitoring page paper pipeline
    plugin port presentation profiling prototype refactoring release report review rewrite
    schema screen script search server setup site study support survey system test testing
    tool training translation tutorial ui version website work workflow""".split()
)


def _head(subject: str) -> str:
    """The main noun: "testing" in "Load testing of 5 pages", "clip" in "20% of the clips"."""
    subject = re.split(r"[:|]\s", subject)[-1].strip(" \t\n-*•|")
    if quantity := _QUANTITY.match(subject):
        subject = subject[quantity.end() :]
    if end := _HEAD_ENDS.search(subject):
        subject = subject[: end.start()]
    words = re.findall(r"[A-Za-z][A-Za-z-]*", subject)
    return words[-1].lower() if words else ""


def _is_one_of(word: str, nouns: frozenset[str]) -> bool:
    return word in nouns or word.removesuffix("s") in nouns


def _given_up(subject: str, word: str, rest: str) -> str:
    """ "denied" if the work was not done, "unclear" if a person has to say, "" if it is neither."""
    head = _head(subject)
    if _is_one_of(head, _THINGS) or _KEPT_FOR.match(rest):
        return ""
    if not re.fullmatch(
        rf"{_PERHAPS_GIVEN_UP}|planned|skip(?:ped)?|drop(?:ped)?", " ".join(word.split()), re.I
    ):
        return "denied"
    if _MEASURED.match(rest) or _BY_SOFTWARE.match(rest):
        return ""
    return "denied" if _is_one_of(head, _WORK) else "unclear"


def _verdict(match: re.Match[str], subject: str, rest: str) -> str:
    groups = match.groupdict()
    if groups.get("state") or groups.get("failed"):
        return "" if _is_one_of(_head(subject), _THINGS) else "denied"
    if word := groups.get("plan"):  # present tense: usually what software does
        verdict = _given_up(subject, word, rest)
        return verdict if _is_one_of(_head(subject), _WORK) else ""
    return _given_up(subject, groups["past"] or "", rest)


def _set_aside_in(text: str) -> list[tuple[str, str]]:
    """(subject, verdict) for every clause of a text that says its subject was set aside."""
    found = []
    for clause in clauses(text):
        if match := _SET_ASIDE.search(clause):
            subject = clause[: match.start()]
            if not _OPENER.search(subject) and not re.search(r"\b(?:I|[Ww]e)\b", subject):
                found.append((subject, _verdict(match, subject, clause[match.end() :])))
        else:
            for status in _STATUS.finditer(clause):
                subject = clause[: status.start()]
                found.append((subject, _verdict(status, subject, clause[status.end() :])))
                break
    return [(subject, verdict) for subject, verdict in found if verdict]


def set_aside(text: str, start: int, end: int) -> str:
    """Do the words around a quote say that its work was given up? "denied", "unclear" or "".

    "[Continuous integration with GitLab CI] was set aside", "We abandoned [the mobile app]".
    """
    if end <= start:
        return ""
    begin = _clause_start(text, start)
    prefix, quote = text[begin:start], text[start:end]
    stop = _CLAUSE_BREAK.search(text, end - 1, end + _LOOK_AHEAD)
    tail = text[end : stop.start()] if stop else text[end : end + _LOOK_AHEAD]
    if gave_up := _GAVE_UP_BEFORE.search(prefix):
        return _given_up(quote, gave_up.group(1), tail)
    own_subject = _is_statement(text, start, end) or re.search(r"\b(?:I|[Ww]e)\b", prefix)
    if not own_subject:
        if status := _STATUS.match(tail):
            return _verdict(status, prefix + quote, tail[status.end() :])
        main = _ASIDE.sub(" ", tail)
        match = _SET_ASIDE.search(main)
        if match and not _NEW_SUBJECT.search(main[: match.start()]):
            return _verdict(match, prefix + quote, main[match.end() :])
    later = (
        "" if stop is None or "\n" in stop.group() else text[stop.end() : stop.end() + _LOOK_AHEAD]
    )
    link = re.search(r",?\s+(?=(?:but|and|which)\b)", tail)
    after = [later, tail[link.end() :] if link else ""]
    return "unclear" if any(_IT_WAS_SET_ASIDE.match(part) for part in after) else ""


# Another noun or verb between a phrase and "was set aside" starts something else.
_NEW_SUBJECT = re.compile(
    r"\b(?:and|or)\s+(?:the|a|an|our|my|its|their)\s|\b(?:is|are|was|were|has|have|had)\b|[;]"
    r"|\b(?:that|which|who|when|where|while|because|since|if|unless|although|though)\b",
    re.I,
)
_IT_WAS_SET_ASIDE = re.compile(
    rf"\s*(?:(?:but|and|however),?\s+)?(?:it|this|that|they|which)\s+(?:was|were|has\s+been|had\s+to\s+be)"
    rf"\s+{_ADVERBS}(?:{_GIVEN_UP}|dropped|skipped)\b",
    re.I,
)


def drops_set_aside(claim: str, quotes: Iterable[str]) -> str:
    """Does a claim use the subject of "X was set aside" as if X was done? Same three answers."""
    if says_not_done(claim):
        return ""
    worst = ""
    wanted = content_stems(claim) - _GENERIC_STEMS
    for quote in quotes:
        denied = _set_aside_in(quote)
        for subject, verdict in denied:
            other = content_stems(quote.replace(subject, " "))
            if wanted & (content_stems(subject) - other):
                worst = "denied" if "denied" in (worst, verdict) else "unclear"
    return worst


def _clause_start(text: str, start: int) -> int:
    clause_start = 0
    for match in _CLAUSE_BREAK.finditer(text, 0, start):
        clause_start = match.end()
    return clause_start


def negation_before(text: str, start: int) -> bool:
    """True if the clause that contains `start` says "not" before the quote begins."""
    return has_negation(text[_clause_start(text, start) : start])


def negation_after(text: str, start: int, end: int) -> bool:
    """True if the words after a quote deny it: "[Load testing with Locust] was never done".

    After a phrase, any denial in the rest of its clause counts. A quote that is a statement of its
    own ("I wrote 42 tests") is denied only by words that take it back ("but never finished them"),
    because "that do not need a database" says nothing against it.
    """
    if end <= start:
        return False
    # The last character is searched too, so that a quote that ends with a full stop ends there.
    stop = _CLAUSE_BREAK.search(text, end - 1, end + _LOOK_AHEAD)
    tail = text[end : stop.start()] if stop else text[end : end + _LOOK_AHEAD]
    if _DENIED_AT_ONCE.match(tail):
        return True
    if _is_statement(text, start, end):
        links = [
            m.end() for m in re.finditer(r",\s*|\s+(?=(?:but|and|which|though|although)\b)", tail)
        ]
        if any(_TAKEN_BACK.match(tail, at) for at in links):
            return True
    elif _denies_what_precedes(tail):
        return True
    if stop is None or "\n" in stop.group():  # another paragraph or list item
        return False
    later = text[stop.end() : stop.end() + _LOOK_AHEAD]
    new_sentence = stop.group().strip() in {".", "!", "?"}
    return bool((_TAKEN_BACK_SENTENCE if new_sentence else _TAKEN_BACK).match(later))


def _is_statement(text: str, start: int, end: int) -> bool:
    """The quote has its own subject and verb ("We ran it", "Python is a must"), or only its "I" or
    "we" is missing ("Wrote 42 tests").
    """
    before = text[_clause_start(text, start) : start]
    return bool(
        re.search(r"\b(?:I|[Ww]e)(?:\s+(?:have|had|also|then|only|first|\w+ly))?\s*$", before)
        or re.search(r"\b(?:I|[Ww]e|[Yy]ou)\s+\w+", text[start:end])
        or re.search(r"\b(?:is|are|was|were)\b", text[start:end])
        or (not before.strip(" \t\n-*•") and _PAST_VERB_FIRST.match(text, start))
    )


class Voice(StrEnum):
    PERSONAL = "personal"
    TEAM = "team"  # the student together with others
    OTHER = "other"  # someone else, or material the student did not make
    NEUTRAL = "neutral"


_OTHER_PERSON = (
    r"(?:my|our)\s+(?:\w+\s+)?(?:partners?|team-?mates?|group-?mates?|class-?mates?|friends?)"
)
_PEER = r"(?:partners?|team-?mates?|group-?mates?|class-?mates?)"
_OWN_TEAM = r"(?:my|our)\s+(?:\w+\s+)?teams?"
_JOINT = re.compile(
    rf"\b{_OTHER_PERSON}\s+and\s+I\b|\bI\s+and\s+{_OTHER_PERSON}\b"
    rf"|\b(?:an?|one|two|three|four|some|another|the)\s+(?:\w+\s+)?{_PEER}\s+and\s+I\b"
    rf"|\b(?:with|alongside)\s+(?:{_OTHER_PERSON}|{_OWN_TEAM}|(?:a|an|one|two|three|four|the|other)\s+\w*\s*"
    r"(?:partners?|team-?mates?|class-?mates?))\b"
    r"|\btogether\b|\bjointly\b|\beach\s+of\s+us\b|\bof\s+us\b",
    re.I,
)
_FIRST_PERSON = re.compile(r"\bI\b(?!/O)|\b[Mm]y\b|\b[Mm]ine\b|\b[Mm]yself\b")
_SHARED = re.compile(r"\b[Ww]e\b|\b[Oo]urs?\b|\bus\b|\b[Oo]urselves\b|\b[Tt]eams?\b")
_SOMEONE_ELSE = re.compile(
    rf"\b(?:{_OTHER_PERSON}|(?:a|an|the|one|another|other)\s+(?:\w+\s+)?"
    r"(?:partners?|team-?mates?|class-?mates?)|partners?|team-?mates?|class-?mates?)\b",
    re.I,
)
# "The template came with React" says nothing about what the student did.
_FROM_ELSEWHERE = re.compile(
    r"\b(?:template|boilerplate|starter(?:\s+\w+)?|skeleton|scaffold\w*|tutorial|generator)\b"
    r"[^.;]{0,40}\b(?:came|comes|provid\w+|includ\w+|contain\w*|had|has|gave|gives|ship(?:s|ped))\b"
    r"|\b(?:came|comes|shipped)\s+with\b|\bgenerated\s+by\b"
    r"|\b(?:copied|forked|taken|provided)\s+(?:from|by)\s+(?:a|the|an)\s+"
    r"(?:template|starter|tutorial|boilerplate|generator|repository|skeleton)\b",
    re.I,
)


# Names of people. The rule must not depend on where a name comes from, so it accepts any script,
# accents, apostrophes, initials and particles, and excludes only known tools and dates.
_NAME_PARTICLES = frozenset(
    "al ap bin bint da de del della den der di dos du el ibn la le van von y".split()
)
# People and tools both "make" and "test" things. With one name, "are built by Astro" describes a
# tool at work, while "was built by Priya" says who did it. A single unknown name in the past tense
# counts as a person: if it is a tool, that costs a highlight, but no teammate loses credit.
_OFTEN_TOOLS = (
    r"(?:written|designed|implemented|created|built|made|drawn|handled|tested|deployed|added|fixed"
    r"|prepared|set\s+up)"
)
_AUTHORED = (
    r"\b(?:authored|coded|programmed|developed|engineered|contributed|refactored|done|led|owned"
    rf"|maintained|{_OFTEN_TOOLS})\b"
)
_AUTHORED_BY = re.compile(rf"{_AUTHORED}(?:(?!{_AUTHORED})[^.;\n]){{0,60}}?\bby\s+(?=\S)", re.I)
_TOOL_AT_WORK = re.compile(rf"\b(?:is|are|get|gets|being)\s+(?:\w+ly\s+)?{_OFTEN_TOOLS}\b", re.I)
_DID_ALONE = re.compile(
    r"(?:\s+(?:has|had|also|then|mainly|mostly))?\s+(?:wrote|drew"
    r"|(?:was|is)\s+(?:responsible\s+for|in\s+charge\s+of)"
    r"|did\s+(?:the|all|most|our)\b(?!\s+(?:trick|job|rest)\b)"
    r"|(?:built|designed|implemented|developed|coded)\s+(?:the|a|an|our|its|all|most)\b)"
)
# Sentences about software start with these, and software also "builds the index".
_SOFTWARE = frozenset(
    """api app application backend bot build cache client code compiler cron database engine export
    frontend function import indexer job library login middleware model module page parser pipeline
    planner program query scheduler script search server service site system test tests tool website
    worker""".split()
)
_AND_ME = re.compile(r"\s+and\s+(?:I|me)\b")


def _looks_like_name(word: str, *, capitals: bool = False) -> bool:
    parts = re.split(r"[-'’]", unicodedata.normalize("NFC", word), maxsplit=1)
    if len(parts) == 2 and parts[0] in _NAME_PARTICLES | {"d", "o"}:  # al-Farsi, d'Angelo
        parts = parts[1:]
    letters = [ch for ch in "".join(parts) if ch not in "-'’."]
    if not letters or letters[0].islower():
        return False
    if any(not ch.isalpha() and unicodedata.category(ch) not in ("Mn", "Mc") for ch in letters):
        return False
    return capitals or len(letters) == 1 or not all(ch.isupper() for ch in letters)  # AWS, CI


def _person_at(text: str, start: int = 0, *, capitals: bool = False) -> tuple[str, int]:
    """The name of a person that begins at `start`, and where it ends. Empty if there is none.

    In a list of credits, a name may be written in capitals.
    """
    name: list[str] = []
    particles: list[str] = []
    end = start
    for match in re.finditer(r"\S+", text[start : start + 120]):
        token = match.group()
        word = token.strip(',;:()[]{}"“”*_`').removesuffix("’s").removesuffix("'s")
        bare = word.strip(".")
        if not name and re.fullmatch(r"@[A-Za-z0-9][\w-]*", bare):
            return bare, start + match.start() + token.index(bare) + len(bare)
        if bare in _NAME_PARTICLES:
            particles.append(bare)
            continue
        # Some names are also common words: "An" and "My" are, but only beside another name.
        common = bare.lower() in _STOPWORDS and (
            not name and (start == 0 or bare.lower() in {"the", "a", "i"})
        )
        if not bare or common or not _looks_like_name(word, capitals=capitals):
            break
        name += [*particles, word]
        particles = []
        end = start + match.start() + token.index(word) + len(word)
        if token[-1] in ",;:)" or (token[-1] == "." and len(bare) > 1):
            break
    known = [word.strip(".").lower() for word in name]
    plain = [w for w in known if w not in _NOT_PEOPLE and w not in _STOPWORDS and len(w) > 1]
    uncased = any(ch.isalpha() and ch.lower() == ch.upper() for w in known for ch in w)
    if not plain and not uncased:
        return "", start
    return " ".join(name).rstrip("."), end - (text[end - 1 : end] == ".")


_AFTER_PARTICIPLE = re.compile(
    r"\s*(?:,|\bby\b|\band\b|\b(?:in|with|for|on|as|at|from|to|using|during|over|within|mainly|mostly"
    r"|entirely|last|this|\w+ly)\b)",
    re.I,
)
_PASSIVE_BEFORE = re.compile(
    r"\b(?:is|are|was|were|be|been|being|got|gets?)\s+(?:\w+ly\s+)?$", re.I
)


def _credited(clause: str, match: re.Match[str]) -> tuple[str, int]:
    """The person after "written by", and where the name ends. Empty for a tool at work, and for
    "I implemented Raft from the paper by Ann Lee" and "fixed a bug reported by Ann Lee".
    """
    verb = re.compile(_AUTHORED, re.I).match(clause, match.start())
    after = verb.end() if verb else match.start()
    if not _PASSIVE_BEFORE.search(clause[max(0, match.start() - 30) : match.start()]) and (
        not _AFTER_PARTICIPLE.match(clause, after)
        or re.search(r"\b(?:I|[Ww]e)\s+(?:\w+ly\s+)?$", clause[: match.start()])
    ):
        return "", match.end()
    by = match.start() + len(match.group().rstrip()) - len("by")
    between = re.findall(r"[\w-]+", clause[after:by])
    if between and _NO_WORK_BEFORE_BY.match(between[-1]):  # "tested on data sent by Ann Lee"
        return "", match.end()
    name, end = _person_at(clause, match.end())
    if " " not in name and _TOOL_AT_WORK.match(clause, _aux_start(clause, match.start())):
        return "", end
    return name, end


def _aux_start(clause: str, at: int) -> int:
    """Where "are" begins in "are built", so that the tense is read with the verb."""
    aux = re.search(
        r"\b(?:is|are|get|gets|being)\s+(?:\w+ly\s+)?$", clause[max(0, at - 30) : at], re.I
    )
    return at - (len(aux.group()) if aux else 0)


def _did_alone(clause: str) -> str:
    """The person in "Sam Lee wrote the scheduler", and nobody in "Script built the index"."""
    name, end = _person_at(clause)
    if not name or name.split()[-1].lower() in _SOFTWARE or not _DID_ALONE.match(clause, end):
        return ""
    return name


def _only_people(text: str) -> bool:
    """True for "My partner" and "Sam Lee, Kim Park", and for nothing with a verb in it."""
    parts = [part.strip() for part in re.split(r",\s*|\s+and\s+", text.strip()) if part.strip()]
    return bool(parts) and all(
        re.fullmatch(
            rf"(?:{_OTHER_PERSON}|(?:an?|one|two|three|four|some|another|the)\s+(?:\w+\s+)?{_PEER})",
            part,
            re.I,
        )
        or _person_at(part) == (part.rstrip("."), len(part.rstrip(".")))
        for part in parts
    )


@dataclass(frozen=True, slots=True)
class _Credit:
    """Work that a clause gives to a person by name, and how sure that is."""

    start: int
    end: int
    name: str
    # "written by Sam Lee" speaks of the whole clause, "room server by Sam Lee" of these words.
    whole: bool = True
    sure: bool = True


_BY = re.compile(r"\bby\s+(?=\S)", re.I)
_BY_ME = re.compile(r"(?:me|myself|us|ourselves|(?:the|our)\s+(?:\w+\s+)?team)\b", re.I)
_CREDITS_INTRO = re.compile(
    r"\b(?:who\s+did\s+what|credits?|contributors?|contributions?|roles?|authors?|parts"
    r"|division\s+of\s+(?:work|labou?r)|work\s+split)\s*[:–—-]",
    re.I,
)
# Not names: "sales by Region", "search by Course Title".
_LABELS = frozenset(
    """age author category city code color colour country course customer date day default
    department difficulty distance district email floor gender genre grade group id index item key
    level line month name number order popularity price priority product province rating region
    room route score semester size species state station status step stop student subject team time
    title type user week year""".split()
)
# Material that a project uses. "The paper by Ann Lee" says nothing about who built the project.
_MATERIAL = frozenset(
    """algorithm article book concept course data dataset font formula icon idea image lecture
    library method music package paper photo picture plugin poem proof quote rule song story talk
    template text theme theorem tutorial video""".split()
)
# "hosted by", "grouped by", "known by": a verb before "by" that is not about authorship. Lower case
# only, because Go and Spring are names.
_NO_WORK_BEFORE_BY = re.compile(
    r"(?:[a-z]\w+(?:ed|ing)|given|known|shown|driven|seen|run|held|taken|chosen|sent|found|kept|sort"
    r"|group|order|filter|rank|index|step|side|one|day|stand|go|stop)$"
)


def _is_verb_before_by(words: Sequence[str]) -> bool:
    """Is the last word before "by" such a verb? The first word of a clause may be a capital."""
    if not words:
        return False
    return bool(_NO_WORK_BEFORE_BY.match(words[-1].lower() if len(words) == 1 else words[-1]))


def _named_after_by(clause: str, match: re.Match[str], *, capitals: bool) -> tuple[str, int]:
    """The person after a "by" that follows a thing and not a verb."""
    before = re.findall(r"[\w+#.-]+", clause[: match.start()])
    if not before or _is_verb_before_by(before):
        return "", match.end()
    name, end = _person_at(clause, match.end(), capitals=capitals)
    if not name or name.split()[-1].lower() in _LABELS:
        return "", match.end()
    return name, end


def _lists_credits(clause: str) -> bool:
    """A clause such as "room server by Priya Nair, database by me"."""
    if _CREDITS_INTRO.search(clause):
        return True
    plain = capitals = 0
    for match in _BY.finditer(clause):
        if _BY_ME.match(clause, match.end()) or _named_after_by(clause, match, capitals=False)[0]:
            plain += 1
        elif " " in _named_after_by(clause, match, capitals=True)[0]:  # "by SAM LEE"
            capitals += 1
    return plain > 0 and plain + capitals > 1


def _credits(clause: str) -> list[_Credit]:
    found: list[_Credit] = []
    for match in _AUTHORED_BY.finditer(clause):
        name, end = _credited(clause, match)
        if name:
            found.append(_Credit(match.start(), end, name))
    if name := _did_alone(clause):
        found.append(_Credit(0, len(clause), name))
    listed = _lists_credits(clause)
    for match in _BY.finditer(clause):
        if any(credit.start <= match.start() < credit.end for credit in found):
            continue
        name, end = _named_after_by(clause, match, capitals=listed)
        shouted = False
        if not name:  # "sound by SAM LEE", which may also be "access by REST API"
            name, end = _named_after_by(clause, match, capitals=True)
            shouted = True
            if " " not in name or clause[end:].strip(" ."):
                continue
        head = _head(clause[: match.start()].rsplit(",", 1)[-1])
        thing = re.findall(r"[\w+#-]+", clause[: match.start()])
        material = _is_one_of(thing[-1].lower() if thing else "", _MATERIAL)
        alone = not clause[end:].strip(" .") and not _VERB.search(clause[: match.start()])
        if not name or (material and not listed and not alone) or not head:
            continue
        full = len(name.split()) > 1 or clause[match.end()] == "@"
        full = full and not shouted and (listed or not material)
        found.append(
            _Credit(
                _thing_start(clause, match.start()), end, name, whole=False, sure=listed or full
            )
        )
    if not found and (label := _THING_AND_NAME.fullmatch(clause)):
        name, end = _person_at(clause, label.start("name"))
        # "Map page: Ingrid Larsen" may be a credit. "Platform: Raspberry Pi" is none.
        if (
            " " in name
            and end >= label.end("name")
            and not _ATTRIBUTE.search(label.group("thing"))
            and name.split()[-1].lower() not in _LABELS
        ):
            found.append(_Credit(0, label.end("name"), name, whole=False, sure=False))
    return sorted(found, key=lambda credit: credit.start)


_THING_AND_NAME = re.compile(
    r"(?P<thing>[^:–—(]{3,60}?)\s*(?::|–|—|\(|\s-\s)\s*(?P<name>[^:–—()\d]{4,50}?)\s*\)?\.?"
)
_ATTRIBUTE = re.compile(
    r"\b(?:stack|languages?|platform|frameworks?|database|tools?|course|grade|theme|licen[sc]e|status"
    r"|version|editor|librar(?:y|ies)|os|hosting|hardware|board|model|dataset|source|based\s+on)\s*$",
    re.I,
)


_VERB = re.compile(
    r"\b(?:is|are|was|were|has|have|had|uses?|used|includes?|shows?|runs?|calls?|contains?|comes?"
    r"|needs?|follows?|implements?|supports?|adds?|reads?|sends?|stores?|loads?|keeps?|I\s+\w+"
    r"|[Ww]e\s+\w+)\b"
)


def _thing_start(clause: str, by: int) -> int:
    """Where the thing before "by" begins: after the last comma or colon, and after a verb."""
    begin = max(clause.rfind(mark, 0, by) for mark in (",", ":", ";", "|", "("))
    begin = begin + 1 if begin >= 0 else 0
    if verb := list(_VERB.finditer(clause, begin, by)):
        begin = verb[-1].end()
        articles = list(re.finditer(r"\b(?:the|an?|our|its)\s", clause[begin:by], re.I))
        if articles:
            begin += articles[-1].start()
    while begin < by and clause[begin].isspace():
        begin += 1
    return begin


def _credit_items(clause: str) -> list[tuple[int, int]]:
    """The items of a list of credits, so that each is somebody's. Otherwise the whole clause."""
    if not _lists_credits(clause):
        return [(0, len(clause))]
    ends = []
    for match in _BY.finditer(clause):
        if mine := _BY_ME.match(clause, match.end()):
            ends.append(mine.end())
            continue
        name, end = _named_after_by(clause, match, capitals=True)
        if not name:  # "written by Sam Lee" in a list
            authored = [m for m in _AUTHORED_BY.finditer(clause) if m.end() == match.end()]
            name, end = _credited(clause, authored[0]) if authored else ("", 0)
        if name:
            ends.append(end)
    items, start = [], 0
    for end in ends[:-1]:
        separator = re.compile(r"\s*(?:,\s*(?:and\s+)?|;\s*|\band\s+|&\s*|/\s*)").match(clause, end)
        if separator and separator.end() > end:
            items.append((start, end))
            start = separator.end()
    return [*items, (start, len(clause))]


def _whole_clause(clause: str, credit: _Credit) -> bool:
    if credit.whole:
        return True
    rest = clause[: credit.start] + " " + clause[credit.end :]
    intro = _CREDITS_INTRO.search(rest)
    rest = rest[intro.end() :] if intro else rest
    return not content_stems(rest) - _GENERIC_STEMS


def credited_people(text: str) -> list[str]:
    """Names of the people to whom the text gives some of the work."""
    names = [credit.name for clause in clauses(text) for credit in _credits(clause)]
    return list(dict.fromkeys(names))


def _shared_with_a_named_person(clause: str) -> bool:
    """ "Sam Lee and I wrote it", "written by Sam Lee and me", "written by me and Sam Lee"."""
    starts = [0, *(m.end() for m in _AUTHORED_BY.finditer(clause))]
    for start in starts:
        name, end = _person_at(clause, start)
        if name and _AND_ME.match(clause, end):
            return True
        if (mine := re.compile(r"me\s+and\s+").match(clause, start)) and _person_at(
            clause, mine.end()
        )[0]:
            return True
    return False


def voice(clause: str) -> Voice:
    """Whose work does this clause describe, as far as its words say?"""
    if _shared_with_a_named_person(clause):
        return Voice.TEAM
    spoken = _voice_without_names(clause)
    # "Our scheduler was written in Go by Sam Lee" is not the team's work.
    if spoken in (Voice.NEUTRAL, Voice.TEAM) and any(
        credit.sure and _whole_clause(clause, credit) for credit in _credits(clause)
    ):
        return Voice.TEAM if _JOINT.search(clause) else Voice.OTHER
    return spoken


def _voice_without_names(clause: str) -> Voice:
    if _JOINT.search(clause):
        return Voice.TEAM
    # "my partner built" and "my team built" must not count as first person.
    without_others = re.sub(rf"\b(?:{_OTHER_PERSON})\b", " ", clause, flags=re.I)
    if _FIRST_PERSON.search(re.sub(rf"\b(?:{_OWN_TEAM})\b", " ", without_others, flags=re.I)):
        return Voice.PERSONAL
    if _FROM_ELSEWHERE.search(clause):
        return Voice.OTHER
    if _SHARED.search(without_others):
        return Voice.TEAM
    return Voice.OTHER if _SOMEONE_ELSE.search(clause) else Voice.NEUTRAL


# Wording that makes a claim read as team work. Narrow on purpose: "shared memory" and
# "key-value pair" are not team wording.
_TEAM_WORDING = re.compile(
    r"\bteam(?:'s|’s|s)?\b|\bteam-?mates?\b|\btogether\b|\bjointly\b|\b(?:we|our)\b|\bpartners?\b"
    r"|\bclass-?mates?\b|\bcollaborat\w+|\bco-(?:designed|developed|built|wrote|created|led|authored)\b",
    re.I,
)


def has_team_wording(text: str) -> bool:
    return bool(_TEAM_WORDING.search(text))


# ---------------------------------------------------------------- numbers

_NUMBER_WORDS = {
    "zero": 0, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    "hundred": 100, "thousand": 1_000, "million": 1_000_000, "dozen": 12,
}  # fmt: skip
_MULTIPLIERS = {"hundred": 100, "thousand": 1_000, "million": 1_000_000, "dozen": 12}
_UNITS = {
    "%": "%", "percent": "%", "x": "x", "times": "x",
    "ms": "ms", "millisecond": "ms", "milliseconds": "ms",
    "s": "s", "sec": "s", "secs": "s", "second": "s", "seconds": "s",
    "min": "min", "mins": "min", "minute": "min", "minutes": "min",
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "day": "day", "days": "day", "week": "week", "weeks": "week",
    "month": "month", "months": "month", "year": "year", "years": "year",
    "kb": "kb", "mb": "mb", "gb": "gb", "tb": "tb",
    "dollar": "$", "dollars": "$",
}  # fmt: skip

_DIGITS = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)*")
_ATTACHED_AFTER = re.compile(r"[A-Za-z]+\d*[A-Za-z]*")
_UNIT_AFTER = re.compile(r"\s*(%)|[\s-]*([A-Za-z]+)")
_RANGE_TO = re.compile(r"\s*(?:-|–|to|and|or)\s*", re.I)


@dataclass(frozen=True, slots=True)
class NumberMention:
    """A number with its unit, or an identifier such as "p95" or "S3" that contains digits."""

    raw: str
    value: float | None
    unit: str
    start: int
    end: int

    @property
    def key(self) -> tuple[str, str]:
        if self.value is None:
            return (self.raw.lower(), "identifier")
        return (f"{self.value:g}", self.unit)


def find_numbers(text: str) -> list[NumberMention]:
    mentions = [*_digit_numbers(text), *_word_numbers(text)]
    mentions.sort(key=lambda m: m.start)
    return _share_range_units(text, mentions)


def _digit_numbers(text: str) -> list[NumberMention]:
    found: list[NumberMention] = []
    pos = 0
    while match := _DIGITS.search(text, pos):
        start, end = match.span()
        pos = end
        prefix_start = start
        while prefix_start > 0 and (
            text[prefix_start - 1].isalpha() or text[prefix_start - 1] == "_"
        ):
            prefix_start -= 1
        attached = _ATTACHED_AFTER.match(text, end)
        suffix = attached.group() if attached else ""
        digits = match.group()

        if prefix_start < start:  # p95, S3, OAuth2
            end += len(suffix)
            found.append(NumberMention(text[prefix_start:end], None, "", prefix_start, end))
        elif digits.count(".") > 1:  # 3.11.2
            found.append(NumberMention(digits, None, "", start, end))
        else:
            value = float(digits.replace(",", ""))
            lowered = suffix.lower()
            unit = ""
            if suffix in ("k", "K", "M"):  # 10k, 2M
                value *= 1_000 if lowered == "k" else 1_000_000
                end += len(suffix)
            elif lowered in _UNITS:  # 200ms, 3x
                unit = _UNITS[lowered]
                end += len(suffix)
            elif suffix and lowered not in ("st", "nd", "rd", "th"):  # 3D, 2FA
                end += len(suffix)
                found.append(NumberMention(text[start:end], None, "", start, end))
                pos = end
                continue
            elif start > 0 and text[start - 1] in "$€£":
                unit = "$"
            else:
                unit = _unit_after(text, end)
            found.append(NumberMention(text[start:end], value, unit, start, end))
        pos = max(pos, end)
    return found


def _word_numbers(text: str) -> list[NumberMention]:
    words = [(m.group().lower(), m.start(), m.end()) for m in re.finditer(r"[A-Za-z]+", text)]
    found: list[NumberMention] = []
    i = 0
    while i < len(words):
        word, start, end = words[i]
        if word not in _NUMBER_WORDS or _preceded_by_digit(text, start):
            i += 1
            continue
        value: float = _NUMBER_WORDS[word]
        j = i + 1
        # twenty-five, two hundred, three thousand
        while j < len(words) and words[j][0] in _NUMBER_WORDS and words[j][1] - end <= 1:
            nxt = words[j][0]
            if nxt in _MULTIPLIERS:
                value *= _MULTIPLIERS[nxt]
            elif value >= 20 and value % 10 == 0 and _NUMBER_WORDS[nxt] < 10:
                value += _NUMBER_WORDS[nxt]
            else:
                break
            end = words[j][2]
            j += 1
        found.append(NumberMention(text[start:end], value, _unit_after(text, end), start, end))
        i = j
    return found


def _preceded_by_digit(text: str, start: int) -> bool:
    return bool(re.search(r"\d\s*$", text[max(0, start - 4) : start]))


def _unit_after(text: str, end: int) -> str:
    match = _UNIT_AFTER.match(text, end)
    if not match:
        return ""
    if match.group(1):
        return "%"
    return _UNITS.get(match.group(2).lower(), "")


def _share_range_units(text: str, mentions: list[NumberMention]) -> list[NumberMention]:
    """In "between 150 and 300 milliseconds", give 150 the unit of 300."""
    result = list(mentions)
    for i in range(len(result) - 2, -1, -1):
        left, right = result[i], result[i + 1]
        shares_unit = left.value is not None and not left.unit and bool(right.unit)
        if shares_unit and _RANGE_TO.fullmatch(text, left.end, right.start):
            result[i] = NumberMention(left.raw, left.value, right.unit, left.start, left.end)
    return result


# Words that start a new phrase. What a number measures is inside its own phrase: in "cut response
# time by 40% using a cache", the cache is not what the 40% is about.
_PHRASE_BREAKS = frozenset(
    "using with via through while when after before and but because so thanks compared".split()
)


_SENTENCE_BREAK = re.compile(r"[.!?;](?:\s|$)|\n\s*\n")
_RANGE_START = re.compile(r"\b\d[\d,.]{0,10}\s*(?:and|to|or|-|–)\s*$")


def _phrase_stems(text: str, mention: NumberMention, words_each_side: int = 3) -> frozenset[str]:
    """Meaning-bearing words of the phrase around a number, inside the same sentence."""
    # Only a few words on each side matter, so a fixed distance keeps the cost of hostile text low.
    before = _SENTENCE_BREAK.split(text[max(0, mention.start - 160) : mention.start])[-1]
    after = _SENTENCE_BREAK.split(text[mention.end : mention.end + 160])[0]
    # In "timeouts between 150 and 300 ms", both numbers belong to the phrase before 150.
    if match := _RANGE_START.search(before[-24:]):
        before = before[: len(before) - len(match.group())]
    near: list[str] = []
    for word in _words_with_letters(reversed(before.split())):
        if word[-1] in ",:" or word.lower() in _PHRASE_BREAKS or len(near) == words_each_side:
            break
        near.append(word)
    taken = len(near)
    for word in _words_with_letters(after.split()):
        if word.lower() in _PHRASE_BREAKS or len(near) - taken == words_each_side:
            break
        near.append(word)
        if word[-1] in ",:":
            break
    return content_stems(" ".join(near))


def _words_with_letters(words: Iterable[str]) -> Iterable[str]:
    """Skip tokens such as a bare % sign, which are not words."""
    return (w for w in words if any(ch.isalnum() for ch in w))


def number_issues(claim: str, quotes: Sequence[str]) -> list[Issue]:
    """Every number in a claim must appear in a quote, with the same unit and a shared context."""
    issues: list[Issue] = []
    quoted: dict[tuple[str, str], list[tuple[str, NumberMention]]] = {}
    for quote in quotes:
        for mention in find_numbers(quote):
            quoted.setdefault(mention.key, []).append((quote, mention))
    phrases: dict[tuple[str, str], list[frozenset[str]]] = {}
    for mention in find_numbers(claim):
        same = quoted.get(mention.key, [])
        if not same:
            issues.append(
                Issue(
                    code="NUMBER_NOT_IN_QUOTE",
                    message=f"'{mention.raw}' is not in the cited quote with the same unit.",
                )
            )
            continue
        around_claim = _phrase_stems(claim, mention)
        if mention.key not in phrases:
            phrases[mention.key] = [_phrase_stems(q, m) for q, m in same[:20]]
        around_quotes = phrases[mention.key]
        comparable = around_claim and all(around_quotes)
        if comparable and not any(around_claim & words for words in around_quotes):
            issues.append(
                Issue(
                    code="NUMBER_CONTEXT_CHANGED",
                    message=f"'{mention.raw}' describes something else in the cited quote.",
                )
            )
    return issues


# ---------------------------------------------------------------- claim vocabulary


@dataclass(frozen=True, slots=True)
class ClaimRule:
    """If `trigger` appears in a claim, `grounding` must appear in a quote."""

    code: str
    message: str
    trigger: re.Pattern[str]
    grounding: re.Pattern[str]
    only_with_number: bool = False
    team_projects_only: bool = False


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.I)


_CHANGE = (
    r"\bimprov\w*|\benhanc\w*|\bbetter\b|\bincreas\w*|\bboost\w*|\brais(?:e|ed|es|ing)\b|\bgr(?:ew|ow)\w*"
    r"|\bgain(?:s|ed)?\b|\breduc\w*|\bdecreas\w*|\bcut(?:s|ting)?\b|\blower\w*|\bshr[ai]nk\w*|\bdrop\w*"
    r"|\bhalv\w*|\bslash\w*|\bminimi[sz]\w*|\beliminat\w*|\bsav(?:e|ed|es|ing)\b|\bfaster\b|\bslower\b|\bsped\b"
    r"|\bspeed\w*|\baccelerat\w*|\boptimi[sz]\w*|\bstreamlin\w*|\boutperform\w*|\bdoubl\w*|\btripl\w*"
    r"|\btwice\b|\bfrom\s+[\d$]\S*(?:\s+\w+)?\s+to\s+[\d$]"
)
_QUALITY_TERMS = (
    "scalab", "robust", "production-ready", "production-grade", "enterprise", "world-class",
    "cutting-edge", "state-of-the-art", "high-performance", "seamless", "fault-toleran",
    "highly available", "real-time", "secure", "reliable", "efficient", "industry",
)  # fmt: skip


def _quality_rules() -> list[ClaimRule]:
    rules = []
    for term in _QUALITY_TERMS:
        pattern = _rx(
            r"\b" + re.escape(term).replace(r"\-", r"[-\s]?").replace(r"\ ", r"[-\s]") + r"\w*"
        )
        rules.append(
            ClaimRule(
                code="QUALITY_NOT_IN_QUOTE",
                message=f"'{term}' is a quality claim that the quote does not make.",
                trigger=pattern,
                grounding=pattern,
            )
        )
    return rules


_LEAD = (
    r"\bled\b|\bspearhead\w*|\bheaded\b|\b(?:leading|lead|leads)\s+(?:a|the|our|my)\b"
    r"|\bteam\s+lead\b|\bleadership\b"
)
_MANAGE = (
    r"\b(?:manag\w+|supervis\w+|oversaw|directed|coordinat\w+|mentor\w+)\s+(?:\w+\s+){0,3}"
    r"(?:teams?|groups?|people|students|engineers|developers|members|teammates|interns)\b"
)
_SOLE = (
    r"\bsole(?:ly)?\b|\bsingle-?handed\w*|\balone\b|\b(?:on|by)\s+my\s*(?:own|self)\b|\bmyself\b"
    r"|\bindependently\b|\bowned\b|\bownership\b|\bentire(?:ly)?\b|\bwhole\b"
)
_SKILL = (
    r"\bexpert\w*|\bmaster(?:y|ed)\b|\bproficien\w*|\bfluen(?:t|cy)\b|\bhighly\s+skilled\b|\bskilled\s+in\b"
    r"|\b(?:deep|extensive|strong|advanced|solid)\s+(?:\w+\s+)?(?:knowledge|understanding|experience|expertise|skills?|background|command)\b"
)
_RECOGNITION = (
    r"\bawards?\b|\baward-winning\b|\bwon\b|\bwinn(?:er|ing)\w*|\bprizes?\b|\bfinalists?\b"
    r"|\b(?:first|second|third)\s+place\b|\branked\b|\bpublished\b|\bpatent\w*|\bcertif\w*"
    r"|\bhonou?r(?:s|ed)?\b|\bnominat\w*|\brecogni[sz]ed\s+(?:by|for|as)\b"
)
_ADOPTION = (
    r"\b(?:used|adopted)\s+by\b|\bcustomers?\b|\bdownload(?:s|ed)\b"
    r"|\b(?:active|daily|weekly|monthly|real)\s+users?\b"
)
_DEPLOY = (
    r"\bdeploy\w*|\bin\s+production\b|\blaunch\w*|\bship(?:ped|s)\b|\breleased?\b|\bwent\s+live\b"
)

# The team can tune this table. Adding a rule makes the planner stricter about one kind of claim.
CLAIM_RULES: tuple[ClaimRule, ...] = (
    ClaimRule(
        "OUTCOME_NOT_IN_QUOTE",
        "The claim reports an improvement or change that the quote does not.",
        _rx(
            r"\bimprov\w*|\benhanc\w*|\bincreas\w*|\bboost\w*|\breduc\w*|\bdecreas\w*|\bhalv\w*|\bslash\w*"
            r"|\bminimi[sz]\w*|\beliminat\w*|\bfaster\b|\bsped\b|\bspeed(?:ing|s)?\s*up\b|\baccelerat\w*"
            r"|\boptimi[sz]\w*|\bstreamlin\w*|\boutperform\w*|\bdoubl\w*|\btripl\w*"
        ),
        _rx(_CHANGE),
    ),
    ClaimRule(
        "OUTCOME_NOT_IN_QUOTE",
        "The claim reports a measured change that the quote does not.",
        _rx(
            r"\bcut(?:s|ting)?\b|\bdrop\w*|\bsav(?:e|ed|es|ing)\b|\blower\w*|\bgain(?:s|ed)?\b"
            r"|\brais(?:e|ed|es|ing)\b|\bgr(?:ew|ow)\w*|\bbetter\b|\btwice\b"
        ),
        _rx(_CHANGE),
        only_with_number=True,
    ),
    ClaimRule(
        "LEADERSHIP_NOT_IN_QUOTE",
        "The claim says the student led or managed people; the quote does not.",
        _rx(f"{_LEAD}|{_MANAGE}"),
        _rx(f"{_LEAD}|{_MANAGE}"),
    ),
    ClaimRule(
        "SOLE_OWNERSHIP_NOT_IN_QUOTE",
        "The claim says one person did all of it; the quote does not.",
        _rx(_SOLE),
        _rx(_SOLE),
        team_projects_only=True,
    ),
    ClaimRule(
        "SKILL_LEVEL_NOT_IN_QUOTE",
        "The claim states a skill level. Using or declaring a tool does not show one.",
        _rx(_SKILL),
        _rx(_SKILL),
    ),
    ClaimRule(
        "RECOGNITION_NOT_IN_QUOTE",
        "The claim reports an award or other recognition; the quote does not.",
        _rx(_RECOGNITION),
        _rx(_RECOGNITION),
    ),
    ClaimRule(
        "ADOPTION_NOT_IN_QUOTE",
        "The claim says that people use or buy the work; the quote does not.",
        _rx(_ADOPTION),
        _rx(_ADOPTION),
    ),
    ClaimRule(
        "DEPLOYMENT_NOT_IN_QUOTE",
        "The claim says the work was deployed or released; the quote does not.",
        _rx(_DEPLOY),
        _rx(_DEPLOY),
    ),
    *_quality_rules(),
)


def vocabulary_issues(claim: str, quotes: Sequence[str], *, is_team_project: bool) -> list[Issue]:
    joined = "\n".join(quotes)
    has_number = bool(find_numbers(claim))
    issues: dict[str, Issue] = {}
    for rule in CLAIM_RULES:
        if rule.only_with_number and not has_number:
            continue
        if rule.team_projects_only and not is_team_project:
            continue
        hit = rule.trigger.search(claim)
        if hit and not rule.grounding.search(joined):
            issues.setdefault(
                rule.code,
                Issue(code=rule.code, message=f"{rule.message} ('{hit.group().strip()}')"),
            )
    return list(issues.values())


# ---------------------------------------------------------------- names and closeness

# Lower-case technology names that the capital-letter rule below would miss.
_KNOWN_TECH = frozenset(
    """airflow angular ansible aws azure bash bootstrap cassandra css cypress django docker
    elasticsearch express fastapi figma firebase flask flutter gcp git github gitlab golang grafana
    graphql grpc hadoop helm html java javascript jenkins jest junit kafka keras kotlin kubernetes
    laravel linux lua matlab mongodb mypy mysql next.js nginx node numpy opencv pandas perl php
    playwright postgres postgresql prometheus pytest python pytorch rabbitmq rails react redis redux
    ruby rust sass scala scikit-learn selenium snowflake spark spring sqlalchemy sqlite svelte swift
    tailwind tensorflow terraform typescript unity vite vue webpack""".split()
)
# Capitalized words after "by" that are no people: "deployed by GitHub Actions", "done by Friday".
_NOT_PEOPLE = _KNOWN_TECH | frozenset(
    """actions admin alembic api astro auth0 bazel black bot boot celery ci circleci cloud cmake
    compose cron cypress dependabot eslint fly engine functions go google gradle heroku hub
    kernel lambda lucene make maps matplotlib maven netlify npm paddle pages pip plotly prettier
    prisma r renovate ruff sentry server services stripe studio supabase swagger travis trivy
    twilio vercel web
    january february march april may june july august september october november december jan
    feb mar apr jun jul aug sep sept oct nov dec monday tuesday wednesday thursday friday
    saturday sunday thanksgiving christmas spring summer fall autumn winter week sprint phase
    milestone default hand design""".split()
)
_NAME_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[.+#-][A-Za-z0-9+#]+)*[+#]*")
_GENERIC_STEMS = frozenset(
    stem(w)
    for w in """built build building created create developed develop implemented implement designed
    design wrote write added add made make helped contributed delivered completed produced set setup
    including include includes covering support supports supporting provided provide run ran feature
    features system application app code team member members teammate teammates result results
    handled handle""".split()
)
MIN_CLOSENESS = 0.6


def names_in(text: str) -> list[str]:
    """Tokens that look like technology or product names: REST, FastAPI, GitLab, pytest."""
    found: list[str] = []
    sentence_start = True
    for match in _NAME_TOKEN.finditer(text):
        token = match.group()
        before = text[: match.start()].rstrip()
        sentence_start = not before or before[-1] in '.!?:;(\u201c"'
        inner_capital = any(ch.isupper() for ch in token[1:])
        capitalized = token[0].isupper() and not sentence_start and token.lower() not in _STOPWORDS
        symbol = token[-1] in "+#"
        if inner_capital or capitalized or symbol or token.lower() in _KNOWN_TECH:
            found.append(token)
    return found


def _name_key(token: str) -> str:
    lowered = token.lower()
    return lowered[:-1] if len(lowered) > 3 and lowered.endswith("s") else lowered


def name_issues(claim: str, sources: Sequence[str]) -> list[Issue]:
    """Every technology or product name in a claim must appear in its sources."""
    known = {_name_key(m.group()) for source in sources for m in _NAME_TOKEN.finditer(source)}
    known |= {part for key in known for part in re.split(r"[.-]", key) if part}
    missing: list[str] = []
    for token in names_in(claim):
        parts = [part for part in token.split("-") if part]
        # In "REST-style", only "REST" is a name.
        named = [p for p in parts if p != p.lower() or p.lower() in _KNOWN_TECH] or parts
        if _name_key(token) not in known and not all(_name_key(p) in known for p in named):
            missing.append(token)
    return [
        Issue(code="NAME_NOT_IN_QUOTE", message=f"'{token}' is not in the cited quote.")
        for token in dict.fromkeys(missing)
    ]


@lru_cache(maxsize=32)
def _words_of(text: str) -> tuple[frozenset[str], str]:
    """Name keys and lower-case text of a document, computed once per document."""
    keys = {_name_key(m.group()) for m in _NAME_TOKEN.finditer(text)}
    keys |= {part for key in keys for part in re.split(r"[.-]", key) if part}
    return frozenset(keys), text.lower()


def mentions(name: str, text: str) -> bool:
    """Does the text mention a technology? "SQL" also matches MySQL; "Java" is not JavaScript."""
    keys, lowered = _words_of(text)
    key = _name_key(name)
    if len(name) >= 3 and name.rstrip("s").isupper():
        return key in lowered
    return key in keys


def unmentioned_names(requirement: str, text: str) -> list[str]:
    """Technologies a requirement names, if the text mentions none of them. Otherwise nothing.

    One mention is enough: "React and TypeScript" may be shown in part. No mention at all means
    that the text cannot show the requirement, however similar it looks.
    """
    names = list(dict.fromkeys(names_in(requirement)))
    return names if names and not any(mentions(name, text) for name in names) else []


def closeness(claim: str, quotes: Sequence[str]) -> float:
    """Share of the claim's meaning-bearing words that its quotes also use."""
    wanted = content_stems(claim) - _GENERIC_STEMS
    if not wanted:
        return 1.0
    return len(wanted & content_stems("\n".join(quotes))) / len(wanted)


# ---------------------------------------------------------------- attribution


@dataclass(frozen=True, slots=True)
class Quoted:
    """A quote where it stands. Who did the work may be said just before or after it."""

    text: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class _Part:
    """The piece of one clause that is quoted: `clause[at : at + len(piece)] == piece`."""

    clause: str
    piece: str
    at: int


def _parts(source: str | Quoted) -> list[_Part]:
    if isinstance(source, str):
        return [_Part(clause, clause, 0) for clause in clauses(source)]
    parts = []
    for start, end in _clause_spans(source.text):
        begin, stop = max(start, source.start), min(end, source.end)
        if begin < stop:
            parts.append(_Part(source.text[start:end], source.text[begin:stop], begin - start))
    return parts


_WE_BEFORE = re.compile(
    r"\b[Ww]e\b|\b(?:[Oo]ur|[Tt]he)\s+(?:\w+\s+)?team\b|\b(?:two|three|four|five)\s+of\s+us\b"
)
_DID = r"(?:wrote|built|made|did|designed|implemented|developed|coded|added|set\s+up)"
_PEER_AFTER = re.compile(
    rf"[^,;]{{0,60}}?\bby\s+(?:{_OTHER_PERSON}|(?:a|an|one|another|the\s+other)\s+(?:\w+\s+)?{_PEER})\b"
    rf"|\s+(?:that|which)\s+(?:{_OTHER_PERSON}|(?:a|one|another)\s+{_PEER})\s+{_DID}\b",
    re.I,
)
_TEAM_AFTER = re.compile(
    r"[^,;]{0,60}?\bby\s+(?:us|(?:the|our)\s+(?:\w+\s+)?team)\b|\s+(?:that|which)\s+we\s+" + _DID,
    re.I,
)
_NAME_AFTER = re.compile(r"\s+(?:that|which)\s+")


def _speaker(part: _Part, *, names: bool) -> Voice:
    """Whose work a piece is. Its own words come first, then the sentence that it is cut from.

    "Implemented snapshotting" is not the student's if the sentence starts with "My partner".
    """
    hear = voice if names else _voice_without_names
    said = hear(part.piece)
    if said in (Voice.OTHER, Voice.TEAM) or part.piece == part.clause:
        return said
    before = part.clause[: part.at]
    after = part.clause[part.at + len(part.piece) :]
    if _JOINT.search(before) or (names and _shared_with_a_named_person(part.clause)):
        return Voice.TEAM
    mine = re.sub(rf"\b(?:{_OTHER_PERSON}|{_OWN_TEAM})\b", " ", before, flags=re.I)
    if said is Voice.PERSONAL or _FIRST_PERSON.search(mine):
        return said
    if _SOMEONE_ELSE.search(before) or _PEER_AFTER.match(after):
        return Voice.OTHER
    if names and _is_named_persons(part, after):
        return Voice.OTHER
    if _WE_BEFORE.search(before) or _TEAM_AFTER.match(after):
        return Voice.TEAM
    return said


def _is_named_persons(part: _Part, after: str) -> bool:
    if relative := _NAME_AFTER.match(after):
        name, end = _person_at(after, relative.end())
        if name and re.compile(rf"\s+{_DID}\b").match(after, end):
            return True
    stop = part.at + len(part.piece)
    for credit in _credits(part.clause):
        begin = 0 if credit.whole else credit.start
        if credit.sure and begin < stop and part.at < credit.end:
            rest = part.piece[: max(begin - part.at, 0)] + " " + part.clause[credit.end : stop]
            if credit.whole or not content_stems(rest) - _GENERIC_STEMS:
                return True
    return False


def _foreign_pieces(
    part: _Part, speaker: Voice, claim: str, *, sure: bool
) -> list[tuple[int, int]]:
    """Ranges of the piece that the sentence gives to a named person."""
    ranges = []
    for credit in _credits(part.clause):
        if credit.sure is not sure:
            continue
        # With its subject: "The scheduler was written by Sam Lee".
        start = 0 if credit.whole and speaker is not Voice.PERSONAL else credit.start
        if not credit.whole and speaker is Voice.PERSONAL:
            # "I integrated the room server by Priya Nair" is about integrating it.
            verb = next(iter(re.findall(r"\w+", claim)), "")
            rest = part.clause[: credit.start] + part.clause[credit.end :]
            if stem(verb) in {stem(word) for word in re.findall(r"\w+", rest)}:
                continue
        begin, stop = max(start - part.at, 0), min(credit.end - part.at, len(part.piece))
        if begin < stop:
            ranges.append((begin, stop))
    return ranges


def _blank(text: str, ranges: Iterable[tuple[int, int]]) -> str:
    for start, end in ranges:
        text = text[:start] + " " * (end - start) + text[end:]
    return text


def usable_for_personal_claim(quotes: Iterable[str | Quoted]) -> list[str]:
    """Clauses of the quotes that are not about the whole team or about someone else."""
    usable = []
    for quote in quotes:
        for part in _parts(quote):
            speaker = _speaker(part, names=True)
            if speaker in (Voice.TEAM, Voice.OTHER):
                continue
            kept = part.piece
            if speaker is not Voice.PERSONAL:
                kept = _blank(kept, _foreign_pieces(part, speaker, "", sure=True)).strip()
            if kept:
                usable.append(kept)
    return usable


def borrowed_words(
    claim: str,
    quotes: Iterable[str | Quoted],
    *,
    is_team_project: bool = True,
    named_people: bool | None = None,
    sure: bool = True,
) -> list[str]:
    """Words of a personal claim that its quotes use only about the team or someone else.

    "Implemented leader election and snapshotting" borrows "snapshotting" from "my partner
    implemented snapshotting", and "Used React" borrows "React" from "the template came with
    React". Two exceptions keep honest claims: a part of the claim that is written as team work
    ("run by the team's CI"), and technology names from shared sentences ("we chose Python"),
    which describe the project and not somebody's contribution. In a solo project "we" is only a
    manner of speaking, and a name may be the student's own, so there names count only on request.
    With `sure=False`, it looks for work that may be somebody's ("front end by Priya").
    """
    by_name = is_team_project if named_people is None else named_people
    own: set[str] = set()
    foreign: set[str] = set()
    for quote in quotes:
        for part in _parts(quote):
            speaker = _speaker(part, names=is_team_project)
            piece = part.piece
            if by_name and speaker is not Voice.OTHER:
                ranges = _foreign_pieces(part, speaker, claim, sure=sure)
                for start, end in ranges:
                    foreign |= content_stems(piece[start:end])
                piece = _blank(piece, ranges)
            stems = content_stems(piece)
            if speaker is Voice.OTHER:
                foreign |= stems
            elif speaker is Voice.TEAM and is_team_project:
                foreign |= stems
                own |= content_stems(" ".join(names_in(piece)))
            else:
                own |= stems
    foreign -= own | _GENERIC_STEMS
    return list(
        dict.fromkeys(
            match.group()
            for part in re.split(r"[;,]", claim)
            if not has_team_wording(part)
            for match in _WORD.finditer(part)
            if content_stems(match.group()) & foreign
        )
    )


# ---------------------------------------------------------------- complete sentences

_DANGLING = frozenset(
    """a an the of to for with and or in on by at from that which when while as is are was were be
    into its their our my than then so because if""".split()
)


def is_cut_off(claim: str) -> bool:
    """A highlight that ends on a word such as "the" or "when a" was cut off."""
    words = re.findall(r"\w+", claim)
    return bool(words) and words[-1].lower() in _DANGLING


def stops_at_line_break(claim: str, text: str, end: int) -> bool:
    """The quote stops where the source wraps a line mid-sentence, and the claim stops with it."""
    rest = text[end:]
    wrapped = re.match(r"[ \t]*\n[ \t]*([a-z])", rest) is not None
    tail = re.findall(r"\w+", claim.lower())[-2:]
    return wrapped and bool(tail) and re.findall(r"\w+", text[:end].lower())[-2:] == tail


def drop_leading_pronoun(claim: str) -> str:
    """ "I wrote 42 tests" becomes "Wrote 42 tests", the usual form of a highlight."""
    rest = re.sub(r"^I(?:\s+have|['’]ve)?\s+(?=[a-z])", "", claim)
    return rest[:1].upper() + rest[1:]


def describes_instead_of_acting(claim: str) -> bool:
    """ "The endpoint locks the row" says what the software does, not what the student did."""
    return bool(re.match(r"(?:the|this|these|that|it|its|there|a|an)\b", claim, re.I))


def mentions_self(claim: str) -> bool:
    return bool(re.search(r"\bI\b(?!/O)|\bmyself\b", claim))
