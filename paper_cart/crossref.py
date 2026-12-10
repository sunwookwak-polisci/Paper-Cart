"""Crossref journal search and new-article fetches."""

from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Callable, Iterable
from urllib.parse import quote, urlencode

import httpx

API = "https://api.crossref.org"
CITATION_SELECT = "subtitle,volume,issue,page,article-number"
# DOIs asked about in one citation lookup; Crossref joins repeated doi filters with OR.
CITATION_BATCH = 40
USER_AGENT = "PaperCart/0.1"
_TAG = re.compile(r"<[^>]+>")
_WHITESPACE = re.compile(r"\s+")
_DOI_PREFIX = re.compile(r"(?i)^https?://(dx\.)?doi\.org/")


class CrossrefError(Exception):
    """A Crossref request failed without including the request URL."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class DoiNotFound(CrossrefError):
    """Crossref has no record for a DOI."""


@dataclass(frozen=True)
class JournalHit:
    title: str
    issns: tuple[str, ...]
    publisher: str


@dataclass(frozen=True)
class PaperHit:
    doi: str
    title: str
    authors: str
    abstract: str | None
    published_date: str | None
    url: str
    volume: str | None = None
    issue: str | None = None
    issue_date: str | None = None
    # Structured names, volume, issue and pages for citations; see citation_fields.
    citation: dict | None = None


@dataclass(frozen=True)
class IssueGroup:
    volume: str | None
    issue: str | None
    date: str | None
    papers: tuple[PaperHit, ...]

    @property
    def label(self) -> str:
        parts: list[str] = []
        if self.volume:
            parts.append(f"Volume {self.volume}")
        if self.issue:
            parts.append(f"Issue {self.issue}")
        return ", ".join(parts) or "Issue"

    @property
    def key(self) -> tuple[str, str]:
        return (self.volume or "", self.issue or "")


@dataclass(frozen=True)
class WorkHit:
    """One article looked up by DOI, with the journal it appeared in."""

    paper: PaperHit
    journal_title: str
    issns: tuple[str, ...]
    publisher: str


def user_agent(mailto: str | None) -> str:
    if mailto:
        return f"{USER_AGENT} (mailto:{mailto})"
    return USER_AGENT


def normalize_issn(value: str) -> str | None:
    raw = value.strip().upper().replace("-", "")
    if not re.fullmatch(r"\d{7}[\dX]", raw):
        return None
    return f"{raw[:4]}-{raw[4:]}"


def normalize_issns(values: Iterable[str]) -> tuple[str, ...]:
    found: list[str] = []
    for value in values:
        issn = normalize_issn(value)
        if issn and issn not in found:
            found.append(issn)
    return tuple(found)


_DOI_SHAPE = re.compile(r"^10\.\d{4,9}/\S+$")
_DOI_LEAD = re.compile(r"(?i)^(doi:\s*|(https?://)?(dx\.)?doi\.org/)")


def parse_doi(value: str) -> str | None:
    """A DOI typed or pasted by hand, or None when it does not look like one.

    Accepts a bare DOI, "doi:10...", or a doi.org link, and drops trailing
    punctuation picked up when copying from a sentence.
    """
    doi = _DOI_LEAD.sub("", value.strip()).strip().rstrip(".,;")
    if not _DOI_SHAPE.match(doi):
        return None
    return doi.lower()


def normalize_doi(value: str) -> str:
    doi = _DOI_PREFIX.sub("", value.strip())
    return doi.lower()


def strip_jats(value: str | None) -> str | None:
    if not value:
        return None
    text = _TAG.sub(" ", value)
    text = html.unescape(text)
    text = _WHITESPACE.sub(" ", text).strip()
    return text or None


def journal_search_url(query: str, *, rows: int = 20, mailto: str | None = None) -> str:
    params = {"query": query, "rows": str(rows)}
    if mailto:
        params["mailto"] = mailto
    return f"{API}/journals?{urlencode(params)}"


def works_url(
    issn: str,
    start: date,
    field: str,
    *,
    rows: int = 100,
    cursor: str = "*",
    mailto: str | None = None,
) -> str:
    date_filter = "from-created-date" if field == "created" else "from-pub-date"
    params = {
        "filter": f"issn:{issn},type:journal-article,{date_filter}:{start.isoformat()}",
        "rows": str(rows),
        "cursor": cursor,
        "select": f"DOI,title,author,abstract,URL,issued,container-title,type,{CITATION_SELECT}",
    }
    if mailto:
        params["mailto"] = mailto
    return f"{API}/works?{urlencode(params)}"


def recent_works_url(
    issn: str,
    *,
    rows: int = 100,
    offset: int = 0,
    mailto: str | None = None,
) -> str:
    """Newest articles first.

    Crossref rejects cursor paging when results are sorted by issue date, and
    it has no journal-issue select. Offset paging can be sorted, and volume
    and issue are enough to group a recent issue.
    """
    params = {
        "filter": f"issn:{issn},type:journal-article",
        "rows": str(rows),
        "offset": str(offset),
        "sort": "issued",
        "order": "desc",
        "select": "DOI,title,author,abstract,URL,issued,volume,issue,container-title,type",
    }
    if mailto:
        params["mailto"] = mailto
    return f"{API}/works?{urlencode(params)}"


def work_url(doi: str, *, mailto: str | None = None) -> str:
    url = f"{API}/works/{quote(doi, safe='/')}"
    if mailto:
        url += "?" + urlencode({"mailto": mailto})
    return url


def fetch_work(
    doi: str,
    *,
    mailto: str | None = None,
    client: httpx.Client | None = None,
) -> WorkHit:
    """Look up one journal article by DOI, however old it is.

    Raises DoiNotFound when Crossref has no record of the DOI, and
    CrossrefError when the DOI is not a journal article.
    """
    owns_client = client is None
    client = client or _client(mailto)
    try:
        try:
            payload = _get_json(client, work_url(doi, mailto=mailto), mailto)
        except CrossrefError as exc:
            if exc.status == 404:
                raise DoiNotFound(f"Crossref has no record of {doi}.") from exc
            raise
    finally:
        if owns_client:
            client.close()
    item = payload.get("message")
    if not isinstance(item, dict):
        raise CrossrefError("Crossref returned an unreadable response.")
    paper = parse_work(item)
    if paper is None:
        raise CrossrefError(f"{doi} is not a journal article, so it can't go in a list.")
    issns = normalize_issns(item.get("ISSN") or [])
    journal_title = _first_text(item.get("container-title"))
    if not issns or not journal_title:
        raise CrossrefError(f"Crossref doesn't say which journal published {doi}.")
    return WorkHit(
        paper=paper,
        journal_title=journal_title,
        issns=issns,
        publisher=_first_text(item.get("publisher")),
    )


def search_journals(
    query: str,
    *,
    mailto: str | None = None,
    client: httpx.Client | None = None,
) -> list[JournalHit]:
    owns_client = client is None
    client = client or _client(mailto)
    try:
        payload = _get_json(client, journal_search_url(query, mailto=mailto), mailto)
    finally:
        if owns_client:
            client.close()
    items = (payload.get("message") or {}).get("items") or []
    hits: list[JournalHit] = []
    for item in items:
        hit = parse_journal(item)
        if hit is not None:
            hits.append(hit)
    return hits


def fetch_papers(
    issns: tuple[str, ...] | list[str],
    start: date,
    *,
    mailto: str | None = None,
    client: httpx.Client | None = None,
    pause: Callable[[], None] | None = None,
) -> list[PaperHit]:
    if pause is None:
        delay = 0.05 if mailto else 1.0

        def pause() -> None:
            time.sleep(delay)

    owns_client = client is None
    client = client or _client(mailto)
    by_doi: dict[str, PaperHit] = {}
    try:
        for issn in issns:
            for field in ("created", "published"):
                for item in _collect_works(client, issn, start, field, mailto, pause):
                    paper = parse_work(item)
                    if paper is not None and paper.doi not in by_doi:
                        by_doi[paper.doi] = paper
    finally:
        if owns_client:
            client.close()
    return list(by_doi.values())


def fetch_recent_issues(
    issns: tuple[str, ...] | list[str],
    issue_count: int,
    *,
    mailto: str | None = None,
    client: httpx.Client | None = None,
    pause: Callable[[], None] | None = None,
    progress: Callable[[float], None] | None = None,
) -> list[IssueGroup]:
    """Return papers in the most recent `issue_count` issues, newest issue first.

    `progress`, if given, is called with a rough share of the work done (0 to 1)
    after each page from Crossref.
    """
    if issue_count < 1:
        return []
    if pause is None:
        delay = 0.05 if mailto else 1.0

        def pause() -> None:
            time.sleep(delay)

    owns_client = client is None
    client = client or _client(mailto)
    by_doi: dict[str, PaperHit] = {}
    try:
        for index, issn in enumerate(issns):

            def report(share: float, index: int = index) -> None:
                if progress is not None:
                    progress((index + share) / len(issns))

            for item in _collect_recent_works(
                client, issn, issue_count, mailto, pause, report
            ):
                paper = parse_work(item)
                if paper is not None and paper.doi not in by_doi:
                    by_doi[paper.doi] = paper
            report(1.0)
    finally:
        if owns_client:
            client.close()
    return select_recent_issues(list(by_doi.values()), issue_count)


def select_recent_issues(papers: Iterable[PaperHit], issue_count: int) -> list[IssueGroup]:
    if issue_count < 1:
        return []
    grouped: dict[tuple[str, str], list[PaperHit]] = {}
    for paper in papers:
        key = issue_key(paper)
        if key is None:
            continue
        grouped.setdefault(key, []).append(paper)
    ranked = sorted(
        grouped,
        key=lambda key: (_group_date(grouped[key]), key[0], key[1]),
        reverse=True,
    )
    selected: list[IssueGroup] = []
    for key in ranked[:issue_count]:
        items = _sorted_issue_papers(grouped[key])
        date = _group_date(items) or None
        selected.append(
            IssueGroup(
                volume=key[0] or None,
                issue=key[1] or None,
                date=date,
                papers=tuple(items),
            )
        )
    return selected


def issue_key(paper: PaperHit) -> tuple[str, str] | None:
    volume = (paper.volume or "").strip()
    issue = (paper.issue or "").strip()
    if not volume and not issue:
        return None
    return (volume, issue)


def parse_journal(item: dict) -> JournalHit | None:
    title = _first_text(item.get("title"))
    issns = normalize_issns(item.get("ISSN") or [])
    if not title or not issns:
        return None
    publisher = _first_text(item.get("publisher"))
    return JournalHit(title=title, issns=issns, publisher=publisher)


def parse_work(item: dict) -> PaperHit | None:
    """One Crossref journal article, or None.

    Titles are never used to skip a work: editorials, corrections and other
    notices are kept, so a real paper is never lost to a title that happens to
    look like a notice. Only works Crossref does not call journal articles
    (figures, datasets, peer reviews) are left out.
    """
    work_type = item.get("type")
    if work_type and work_type != "journal-article":
        return None
    title = _first_text(item.get("title"))
    doi = normalize_doi(str(item.get("DOI") or ""))
    if not title or not doi:
        return None
    volume, issue, issue_date = _issue_fields(item)
    return PaperHit(
        doi=doi,
        title=title,
        authors=format_authors(item.get("author")),
        abstract=strip_jats(item.get("abstract")),
        published_date=format_issued(item.get("issued")),
        url=f"https://doi.org/{doi}",
        volume=volume,
        issue=issue,
        issue_date=issue_date,
        citation=citation_fields(item),
    )


def citation_fields(item: dict) -> dict:
    """The parts of a Crossref work a citation needs beyond the stored columns."""
    fields: dict = {"authors": citation_authors(item.get("author"))}
    subtitle = _first_text(item.get("subtitle"))
    if subtitle:
        fields["subtitle"] = _WHITESPACE.sub(" ", html.unescape(_TAG.sub("", subtitle))).strip()
    volume, issue, _ = _issue_fields(item)
    for key, value in (
        ("volume", volume),
        ("issue", issue),
        ("page", _token(item.get("page"))),
        ("article_number", _token(item.get("article-number"))),
    ):
        if value:
            fields[key] = value
    return fields


def citation_authors(authors: object) -> list[dict]:
    if not isinstance(authors, list):
        return []
    names: list[dict] = []
    for author in authors:
        if not isinstance(author, dict):
            continue
        literal = str(author.get("name") or "").strip()
        if literal:
            names.append({"name": literal})
            continue
        name = {
            key: str(author.get(key) or "").strip()
            for key in ("given", "family", "suffix")
            if str(author.get(key) or "").strip()
        }
        if name.get("family") or name.get("given"):
            names.append(name)
    return names


def citations_url(dois: Iterable[str], *, mailto: str | None = None) -> str:
    dois = list(dois)
    params = {
        "filter": ",".join(f"doi:{doi}" for doi in dois),
        "rows": str(len(dois)),
        "select": f"DOI,author,{CITATION_SELECT}",
    }
    if mailto:
        params["mailto"] = mailto
    return f"{API}/works?{urlencode(params)}"


def fetch_citations(
    dois: Iterable[str],
    *,
    mailto: str | None = None,
    client: httpx.Client | None = None,
    pause: Callable[[], None] | None = None,
) -> dict[str, dict]:
    """Citation fields for papers saved before Paper Cart kept them, by DOI.

    A DOI Crossref does not return is left out of the result.
    """
    if pause is None:
        delay = 0.05 if mailto else 1.0

        def pause() -> None:
            time.sleep(delay)

    wanted = [normalize_doi(doi) for doi in dois if normalize_doi(doi)]
    owns_client = client is None
    client = client or _client(mailto)
    found: dict[str, dict] = {}
    try:
        for start in range(0, len(wanted), CITATION_BATCH):
            batch = wanted[start : start + CITATION_BATCH]
            payload = _get_json(client, citations_url(batch, mailto=mailto), mailto)
            pause()
            for item in (payload.get("message") or {}).get("items") or []:
                if not isinstance(item, dict):
                    continue
                doi = normalize_doi(str(item.get("DOI") or ""))
                if doi in batch:
                    found[doi] = citation_fields(item)
    finally:
        if owns_client:
            client.close()
    return found


def format_authors(authors: object) -> str:
    if not isinstance(authors, list):
        return ""
    names: list[str] = []
    for author in authors:
        if not isinstance(author, dict):
            continue
        literal = str(author.get("name") or "").strip()
        if literal:
            names.append(literal)
            continue
        given = str(author.get("given") or "").strip()
        family = str(author.get("family") or "").strip()
        name = f"{given} {family}".strip()
        if name:
            names.append(name)
    return ", ".join(names)


def format_issued(issued: object) -> str | None:
    if not isinstance(issued, dict):
        return None
    parts = issued.get("date-parts") or []
    if not parts or not isinstance(parts[0], list) or not parts[0]:
        return None
    numbers = parts[0]
    try:
        year = int(numbers[0])
    except (TypeError, ValueError):
        return None
    if len(numbers) == 1:
        return f"{year:04d}"
    try:
        month = int(numbers[1])
    except (TypeError, ValueError):
        return f"{year:04d}"
    if len(numbers) == 2:
        return f"{year:04d}-{month:02d}"
    try:
        day = int(numbers[2])
    except (TypeError, ValueError):
        return f"{year:04d}-{month:02d}"
    return f"{year:04d}-{month:02d}-{day:02d}"


def _collect_recent_works(
    client: httpx.Client,
    issn: str,
    issue_count: int,
    mailto: str | None,
    pause: Callable[[], None],
    progress: Callable[[float], None] | None = None,
) -> list[dict]:
    offset = 0
    rows = 100
    seen_offsets: set[int] = set()
    found: list[dict] = []
    parsed: list[PaperHit] = []
    while offset not in seen_offsets and offset < 10_000 and len(found) < 2000:
        seen_offsets.add(offset)
        payload = _get_json(
            client,
            recent_works_url(issn, rows=rows, offset=offset, mailto=mailto),
            mailto,
        )
        pause()
        message = payload.get("message") or {}
        items = [item for item in (message.get("items") or []) if isinstance(item, dict)]
        if not items:
            break
        found.extend(items)
        page_keys: set[tuple[str, str]] = set()
        for item in items:
            paper = parse_work(item)
            if paper is None:
                continue
            parsed.append(paper)
            key = issue_key(paper)
            if key is not None:
                page_keys.add(key)
        groups = select_recent_issues(parsed, issue_count)
        distinct = {key for paper in parsed if (key := issue_key(paper))}
        if progress is not None:
            # Hold back the last tenth: one more page may be needed to confirm the cutoff.
            progress(0.9 * min(len(distinct), issue_count) / issue_count)
        if (
            len(distinct) > issue_count
            and page_keys
            and page_keys.isdisjoint(group.key for group in groups)
        ):
            break
        total = message.get("total-results")
        if isinstance(total, int) and not isinstance(total, bool):
            if offset + len(items) >= total:
                break
        elif len(items) < rows:
            break
        offset += rows
    return found


def _issue_fields(item: dict) -> tuple[str | None, str | None, str | None]:
    volume = _token(item.get("volume")) or None
    issue = _token(item.get("issue")) or None
    issue_date = None
    journal_issue = item.get("journal-issue")
    if isinstance(journal_issue, dict):
        if not issue:
            issue = _token(journal_issue.get("issue")) or None
        issue_date = format_issued(journal_issue.get("published-print")) or format_issued(
            journal_issue.get("published-online")
        )
    return volume, issue, issue_date


def _token(value: object) -> str:
    if isinstance(value, list):
        return _token(value[0]) if value else ""
    if value is None or isinstance(value, bool):
        return ""
    return str(value).strip()


def _group_date(papers: list[PaperHit]) -> str:
    dates = [paper.issue_date or paper.published_date or "" for paper in papers]
    return max(dates) if dates else ""


def _sorted_issue_papers(papers: list[PaperHit]) -> list[PaperHit]:
    dated = [paper for paper in papers if paper.published_date]
    undated = [paper for paper in papers if not paper.published_date]
    dated.sort(key=lambda paper: paper.title.casefold())
    dated.sort(key=lambda paper: paper.published_date or "", reverse=True)
    undated.sort(key=lambda paper: paper.title.casefold())
    return dated + undated


def _collect_works(
    client: httpx.Client,
    issn: str,
    start: date,
    field: str,
    mailto: str | None,
    pause: Callable[[], None],
) -> list[dict]:
    cursor = "*"
    seen_cursors: set[str] = set()
    found: list[dict] = []
    while cursor not in seen_cursors and len(found) < 2000:
        seen_cursors.add(cursor)
        payload = _get_json(
            client,
            works_url(issn, start, field, cursor=cursor, mailto=mailto),
            mailto,
        )
        pause()
        message = payload.get("message") or {}
        items = message.get("items") or []
        if not items:
            break
        found.extend(item for item in items if isinstance(item, dict))
        next_cursor = message.get("next-cursor")
        if not next_cursor or next_cursor == cursor:
            break
        cursor = str(next_cursor)
    return found


def _get_json(client: httpx.Client, url: str, mailto: str | None) -> dict:
    headers = {"User-Agent": user_agent(mailto), "Accept": "application/json"}
    delay = 1.0
    for attempt in range(4):
        try:
            response = client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise CrossrefError("Crossref could not be reached.") from exc
        if response.status_code == 429 and attempt < 3:
            time.sleep(_retry_after(response, delay))
            delay *= 2
            continue
        if response.status_code == 429:
            raise CrossrefError("Crossref asked us to slow down. Try again in a moment.")
        if response.status_code >= 400:
            raise CrossrefError(
                f"Crossref returned {response.status_code}.", status=response.status_code
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise CrossrefError("Crossref returned an unreadable response.") from exc
        if not isinstance(payload, dict):
            raise CrossrefError("Crossref returned an unreadable response.")
        return payload
    raise CrossrefError("Crossref asked us to slow down. Try again in a moment.")


def _retry_after(response: httpx.Response, fallback: float) -> float:
    raw = response.headers.get("Retry-After", "")
    try:
        wait = float(raw)
    except ValueError:
        wait = fallback
    return min(max(wait, 0.0), 10.0)


def _client(mailto: str | None) -> httpx.Client:
    return httpx.Client(
        timeout=30.0,
        follow_redirects=True,
        headers={"User-Agent": user_agent(mailto), "Accept": "application/json"},
    )


def _first_text(value: object) -> str:
    if isinstance(value, list):
        return str(value[0]).strip() if value else ""
    if isinstance(value, str):
        return value.strip()
    return ""
