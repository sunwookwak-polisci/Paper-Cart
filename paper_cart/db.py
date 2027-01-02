"""SQLite library. Reading status is never overwritten by a refresh."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Sequence

STATUSES = ("new", "read_later", "reading", "done", "dismissed", "removed")
ALL_PAPERS = "all"
STARRED = "starred"

MILESTONES = {"read_later": "sorted", "reading": "started", "done": "completed"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS journals (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    primary_issn TEXT NOT NULL UNIQUE,
    issns TEXT NOT NULL,
    publisher TEXT NOT NULL DEFAULT '',
    subscribed INTEGER NOT NULL DEFAULT 1,
    last_checked_at TEXT,
    created_at TEXT NOT NULL,
    sort_rank INTEGER
);

CREATE TABLE IF NOT EXISTS cart_items (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    publisher TEXT NOT NULL DEFAULT '',
    issns TEXT NOT NULL,
    primary_issn TEXT NOT NULL UNIQUE,
    added_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS papers (
    doi TEXT PRIMARY KEY,
    journal_id INTEGER NOT NULL REFERENCES journals(id),
    journal_title TEXT NOT NULL,
    title TEXT NOT NULL,
    authors TEXT NOT NULL DEFAULT '',
    abstract TEXT,
    published_date TEXT,
    url TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    status_updated_at TEXT NOT NULL,
    first_completed_at TEXT,
    first_started_at TEXT,
    first_sorted_at TEXT,
    citation_data TEXT,
    starred INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS papers_status ON papers(status);
CREATE INDEX IF NOT EXISTS papers_journal ON papers(journal_id);
"""


@dataclass(frozen=True)
class Journal:
    id: int
    title: str
    primary_issn: str
    issns: tuple[str, ...]
    publisher: str
    subscribed: bool
    last_checked_at: str | None
    sort_rank: int | None


@dataclass(frozen=True)
class CartItem:
    id: int
    title: str
    publisher: str
    issns: tuple[str, ...]


@dataclass(frozen=True)
class Paper:
    doi: str
    journal_title: str
    title: str
    authors: str
    abstract: str | None
    published_date: str | None
    url: str
    status: str
    # JSON from crossref.citation_fields, or None until Crossref has been asked.
    citation_data: str | None = None
    starred: bool = False


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class LibraryUnavailable(Exception):
    """The library file was renamed or removed before this request could open it."""


_GATE = threading.RLock()


def library_lock():
    """Serialize opens of a library file with a swap or rename of that file."""
    return _GATE


@contextmanager
def connect(db_path: Path, *, create: bool = False) -> Iterator[sqlite3.Connection]:
    with _GATE:
        path = Path(db_path)
        if not create and not path.is_file():
            raise LibraryUnavailable(str(path))
        try:
            if create:
                connection = sqlite3.connect(path)
            else:
                connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=rw", uri=True)
        except sqlite3.OperationalError as exc:
            if not create and not path.is_file():
                raise LibraryUnavailable(str(path)) from exc
            raise
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path, create=True) as connection:
        connection.executescript(SCHEMA)
        connection.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in connection.execute("PRAGMA table_info(journals)")}
        if "sort_rank" not in columns:
            connection.execute("ALTER TABLE journals ADD COLUMN sort_rank INTEGER")
        paper_columns = {row[1] for row in connection.execute("PRAGMA table_info(papers)")}
        if "citation_data" not in paper_columns:
            connection.execute("ALTER TABLE papers ADD COLUMN citation_data TEXT")
        if "starred" not in paper_columns:
            connection.execute("ALTER TABLE papers ADD COLUMN starred INTEGER NOT NULL DEFAULT 0")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS papers_starred ON papers(status) WHERE starred = 1"
        )
        for status, event in MILESTONES.items():
            column = f"first_{event}_at"
            if column not in paper_columns:
                connection.execute(f"ALTER TABLE papers ADD COLUMN {column} TEXT")
                # The latest move is recoverable only for papers still in that status.
                connection.execute(
                    f"UPDATE papers SET {column} = status_updated_at WHERE status = ?", (status,)
                )
            connection.execute(
                f"CREATE INDEX IF NOT EXISTS papers_{event} ON papers({column}) "
                f"WHERE {column} IS NOT NULL"
            )


def subscribe_journal(
    db_path: Path,
    *,
    title: str,
    issns: tuple[str, ...],
    publisher: str,
) -> int:
    primary = issns[0]
    payload = json.dumps(list(issns))
    with connect(db_path) as connection:
        existing = connection.execute(
            "SELECT id FROM journals WHERE primary_issn = ?",
            (primary,),
        ).fetchone()
        if existing is None:
            # A paper added by DOI may have saved this journal under another of its ISSNs.
            existing = next(
                (
                    row
                    for row in connection.execute("SELECT id, issns FROM journals ORDER BY id")
                    if set(issns) & set(json.loads(row["issns"]))
                ),
                None,
            )
        if existing is not None:
            connection.execute(
                """
                UPDATE journals
                SET title = ?, issns = ?, publisher = ?, subscribed = 1
                WHERE id = ?
                """,
                (title, payload, publisher, existing["id"]),
            )
            return int(existing["id"])
        cursor = connection.execute(
            """
            INSERT INTO journals
                (title, primary_issn, issns, publisher, subscribed, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (title, primary, payload, publisher, utcnow()),
        )
        return int(cursor.lastrowid)


def unsubscribe_journal(db_path: Path, journal_id: int) -> None:
    with connect(db_path) as connection:
        connection.execute(
            "UPDATE journals SET subscribed = 0 WHERE id = ?",
            (journal_id,),
        )


def get_journal(db_path: Path, journal_id: int) -> Journal | None:
    with connect(db_path) as connection:
        row = connection.execute(
            "SELECT * FROM journals WHERE id = ?",
            (journal_id,),
        ).fetchone()
    if row is None:
        return None
    return _journal_from_row(row)


def list_journals(db_path: Path, *, subscribed_only: bool = False) -> list[Journal]:
    query = "SELECT * FROM journals"
    if subscribed_only:
        query += " WHERE subscribed = 1"
    query += " ORDER BY title COLLATE NOCASE"
    with connect(db_path) as connection:
        rows = connection.execute(query).fetchall()
    return [_journal_from_row(row) for row in rows]


def upsert_papers(
    db_path: Path,
    journal_id: int,
    journal_title: str,
    papers: list,
) -> int:
    """Insert new papers and refresh metadata. Existing reading status stays."""
    added = 0
    now = utcnow()
    with connect(db_path) as connection:
        for paper in papers:
            fields = getattr(paper, "citation", None)
            citation = json.dumps(fields, ensure_ascii=False) if fields is not None else None
            existing = connection.execute(
                "SELECT 1 FROM papers WHERE doi = ?",
                (paper.doi,),
            ).fetchone()
            if existing is None:
                connection.execute(
                    """
                    INSERT INTO papers (
                        doi, journal_id, journal_title, title, authors, abstract,
                        published_date, url, first_seen_at, status, status_updated_at,
                        citation_data
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
                    """,
                    (
                        paper.doi,
                        journal_id,
                        journal_title,
                        paper.title,
                        paper.authors,
                        paper.abstract,
                        paper.published_date,
                        paper.url,
                        now,
                        now,
                        citation,
                    ),
                )
                added += 1
                continue
            connection.execute(
                """
                UPDATE papers SET
                    title = ?,
                    authors = ?,
                    abstract = COALESCE(?, abstract),
                    published_date = COALESCE(?, published_date),
                    url = ?,
                    citation_data = COALESCE(?, citation_data)
                WHERE doi = ?
                """,
                (
                    paper.title,
                    paper.authors,
                    paper.abstract,
                    paper.published_date,
                    paper.url,
                    citation,
                    paper.doi,
                ),
            )
    return added


def paper_status(db_path: Path, doi: str) -> str | None:
    with connect(db_path) as connection:
        row = connection.execute("SELECT status FROM papers WHERE doi = ?", (doi,)).fetchone()
    return None if row is None else str(row["status"])


def add_paper(db_path: Path, work, status: str) -> str | None:
    """Save one paper looked up by DOI straight into a list.

    `work` is a crossref.WorkHit. A journal the library doesn't know yet is
    saved unsubscribed, so its papers group under it without a refresh ever
    fetching the rest of it. Returns None when the paper was added, or the
    list it is already in, which is left for the caller to move with history.
    """
    if status not in STATUSES or status == "removed":
        raise ValueError(status)
    paper = work.paper
    with connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT status FROM papers WHERE doi = ?", (paper.doi,)
        ).fetchone()
        if existing is not None:
            return str(existing["status"])
        journal_id = _journal_for_issns(connection, work.journal_title, work.issns, work.publisher)
        now = utcnow()
        event = MILESTONES.get(status)
        first = {f"first_{name}_at": now if name == event else None for name in MILESTONES.values()}
        fields = getattr(paper, "citation", None)
        connection.execute(
            """
            INSERT INTO papers (
                doi, journal_id, journal_title, title, authors, abstract,
                published_date, url, first_seen_at, status, status_updated_at,
                citation_data, first_sorted_at, first_started_at, first_completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                paper.doi,
                journal_id,
                work.journal_title,
                paper.title,
                paper.authors,
                paper.abstract,
                paper.published_date,
                paper.url,
                now,
                status,
                now,
                json.dumps(fields, ensure_ascii=False) if fields is not None else None,
                first["first_sorted_at"],
                first["first_started_at"],
                first["first_completed_at"],
            ),
        )
    return None


def _journal_for_issns(
    connection: sqlite3.Connection, title: str, issns: Sequence[str], publisher: str
) -> int:
    """The journal sharing an ISSN with `issns`, saved unsubscribed if there is none."""
    wanted = set(issns)
    matches = [
        row
        for row in connection.execute("SELECT id, issns, subscribed FROM journals")
        if wanted & set(json.loads(row["issns"]))
    ]
    if matches:
        matches.sort(key=lambda row: (not row["subscribed"], row["id"]))
        return int(matches[0]["id"])
    cursor = connection.execute(
        """
        INSERT INTO journals (title, primary_issn, issns, publisher, subscribed, created_at)
        VALUES (?, ?, ?, ?, 0, ?)
        """,
        (title, issns[0], json.dumps(list(issns)), publisher, utcnow()),
    )
    return int(cursor.lastrowid)


def mark_checked(db_path: Path, journal_id: int, when: str | None = None) -> None:
    with connect(db_path) as connection:
        connection.execute(
            "UPDATE journals SET last_checked_at = ? WHERE id = ?",
            (when or utcnow(), journal_id),
        )


@dataclass(frozen=True)
class StatusChange:
    """One paper's move, with both timestamps so undo and redo restore them exactly."""

    doi: str
    title: str
    before: str
    before_at: str
    after: str
    after_at: str
    first_for_status: bool = False


def _starred_count(connection: sqlite3.Connection) -> int:
    return connection.execute(
        "SELECT COUNT(*) FROM papers WHERE starred = 1 AND status != 'removed'"
    ).fetchone()[0]


def set_starred(db_path: Path, doi: str, starred: bool) -> int | None:
    """Return the new Starred count, or None if the paper doesn't exist."""
    with connect(db_path) as connection:
        changed = connection.execute(
            "UPDATE papers SET starred = ? WHERE doi = ?", (starred, doi)
        )
        return _starred_count(connection) if changed.rowcount else None


def set_status(db_path: Path, doi: str, status: str) -> bool:
    found, _ = move_papers(db_path, [doi], status)
    return found > 0


def set_statuses(db_path: Path, dois: Sequence[str], status: str) -> int:
    """Move several papers at once and return how many were found.

    Removal still applies only to dismissed papers.
    """
    found, _ = move_papers(db_path, dois, status)
    return found


def move_papers(
    db_path: Path, dois: Sequence[str], status: str
) -> tuple[int, list[StatusChange]]:
    """Move papers to a status. Return how many were found and what changed.

    Removal still applies only to dismissed papers.
    """
    found, changes, _ = _move(db_path, dois, status, only_from=None)
    return found, changes


def move_papers_from(
    db_path: Path, dois: Sequence[str], status: str, source: str
) -> tuple[int, list[StatusChange], int]:
    """Move papers that are still in `source` to `status`.

    A button on an out-of-date page must never pull a paper out of the list
    it has moved to since. Returns how many papers were found, what changed,
    and how many were left alone because they are no longer in `source`.
    """
    if source not in STATUSES and source not in (ALL_PAPERS, STARRED):
        raise ValueError(source)
    return _move(db_path, dois, status, only_from=source)


def _move(
    db_path: Path, dois: Sequence[str], status: str, *, only_from: str | None
) -> tuple[int, list[StatusChange], int]:
    if status not in STATUSES:
        raise ValueError(status)
    unique = list(dict.fromkeys(dois))
    if not unique:
        return 0, [], 0
    placeholders = ", ".join("?" for _ in unique)
    event = MILESTONES.get(status)
    column = f"first_{event}_at" if event else None
    with connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            f"SELECT doi, title, status, status_updated_at, starred, {column or 'NULL'} AS first_at "
            f"FROM papers WHERE doi IN ({placeholders})",
            unique,
        ).fetchall()
        by_doi = {row["doi"]: row for row in rows}
        if only_from in (ALL_PAPERS, STARRED):
            # Neither mixed-status list includes the trash.
            allowed = set(STATUSES) - {"removed"}
        else:
            allowed = {only_from}
        elsewhere = [
            doi
            for doi in unique
            if doi in by_doi
            and only_from is not None
            and by_doi[doi]["status"] != status
            and (
                by_doi[doi]["status"] not in allowed
                or (only_from == STARRED and not by_doi[doi]["starred"])
            )
        ]
        movable = [
            by_doi[doi]
            for doi in unique
            if doi in by_doi and by_doi[doi]["status"] != status and doi not in elsewhere
        ]
        if status == "removed" and any(row["status"] != "dismissed" for row in movable):
            raise ValueError("Only dismissed papers can be removed.")
        now = utcnow()
        changes = [
            StatusChange(
                doi=row["doi"],
                title=row["title"],
                before=row["status"],
                before_at=row["status_updated_at"],
                after=status,
                after_at=now,
                first_for_status=column is not None and row["first_at"] is None,
            )
            for row in movable
        ]
        if changes:
            extra = f", {column} = COALESCE({column}, :stamp)" if column else ""
            connection.executemany(
                f"UPDATE papers SET status = :status, status_updated_at = :stamp{extra} WHERE doi = :doi",
                [{"status": status, "stamp": now, "doi": change.doi} for change in changes],
            )
    return len(rows), changes, len(elsewhere)


def replay_changes(
    db_path: Path, changes: Sequence[StatusChange], *, undo: bool
) -> list[StatusChange]:
    """Undo or redo recorded moves and return the ones that still applied.

    A paper is skipped when its status no longer matches the recorded side,
    so an old step never overwrites a later choice.
    """
    applied: list[StatusChange] = []
    with connect(db_path) as connection:
        for change in changes:
            expected, expected_at, target, target_at = (
                (change.after, change.after_at, change.before, change.before_at)
                if undo
                else (change.before, change.before_at, change.after, change.after_at)
            )
            extra = ""
            if change.first_for_status:
                column = f"first_{MILESTONES[change.after]}_at"
                extra = f", {column} = :first_at"
            cursor = connection.execute(
                f"UPDATE papers SET status = :target, status_updated_at = :target_at{extra} "
                "WHERE doi = :doi AND status = :expected AND status_updated_at = :expected_at",
                {"target": target, "target_at": target_at, "first_at": None if undo else change.after_at,
                 "doi": change.doi, "expected": expected, "expected_at": expected_at},
            )
            if cursor.rowcount:
                applied.append(change)
    return applied


def list_papers(
    db_path: Path, status: str, *, query: str = "", oldest_first: bool = False
) -> list[Paper]:
    """List papers in one status, All, or Starred. Both mixed lists exclude the trash.
    Newest first unless oldest_first; papers without a date always come last."""
    statement = """
        SELECT doi, journal_title, title, authors, abstract, published_date, url, status,
               citation_data, starred
        FROM papers
    """
    if status in (ALL_PAPERS, STARRED):
        statement += " WHERE status != 'removed'"
        if status == STARRED:
            statement += " AND starred = 1"
        parameters: list[object] = []
    else:
        statement += " WHERE status = ?"
        parameters = [status]
    for term in query.split():
        like = _like_term(term)
        statement += """
            AND (
                title LIKE ? ESCAPE '\\'
                OR authors LIKE ? ESCAPE '\\'
                OR IFNULL(abstract, '') LIKE ? ESCAPE '\\'
                OR journal_title LIKE ? ESCAPE '\\'
                OR doi LIKE ? ESCAPE '\\'
            )
        """
        parameters.extend((like, like, like, like, like))
    direction = "ASC" if oldest_first else "DESC"
    statement += f"""
        ORDER BY published_date IS NULL, published_date {direction},
                 first_seen_at {direction}, title COLLATE NOCASE
    """
    with connect(db_path) as connection:
        return [
            Paper(*row[:-1], starred=bool(row["starred"]))
            for row in connection.execute(statement, parameters)
        ]


def dois_missing_citations(db_path: Path, limit: int) -> list[str]:
    """Papers saved before Paper Cart kept citation fields, newest first."""
    with connect(db_path) as connection:
        rows = connection.execute(
            """
            SELECT doi FROM papers
            WHERE citation_data IS NULL AND status != 'removed'
            ORDER BY first_seen_at DESC, doi
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [row["doi"] for row in rows]


def save_citations(db_path: Path, asked: Sequence[str], found: dict[str, dict]) -> None:
    """Store looked-up citation fields. A DOI Crossref did not know is stored as {}
    so it is not asked about again; its citation uses the saved names alone."""
    with connect(db_path) as connection:
        for doi in asked:
            fields = found.get(doi, {})
            connection.execute(
                "UPDATE papers SET citation_data = ? WHERE doi = ? AND citation_data IS NULL",
                (json.dumps(fields, ensure_ascii=False), doi),
            )


def list_counts(db_path: Path) -> dict[str, int]:
    counts = {status: 0 for status in STATUSES}
    with connect(db_path) as connection:
        rows = connection.execute(
            "SELECT status, COUNT(*) AS n FROM papers GROUP BY status"
        ).fetchall()
        counts[STARRED] = _starred_count(connection)
    for row in rows:
        if row["status"] in STATUSES:
            counts[row["status"]] = int(row["n"])
    counts[ALL_PAPERS] = sum(counts[status] for status in STATUSES if status != "removed")
    return counts


def get_setting(db_path: Path, key: str, default: str) -> str:
    return get_settings(db_path, key).get(key, default)


def get_settings(db_path: Path, *keys: str) -> dict[str, str]:
    """Read the requested preferences together, omitting missing keys."""
    if not keys:
        return {}
    placeholders = ", ".join("?" for _ in keys)
    with connect(db_path) as connection:
        rows = connection.execute(
            f"SELECT key, value FROM settings WHERE key IN ({placeholders})", keys
        )
        return {row["key"]: str(row["value"]) for row in rows}


def set_setting(db_path: Path, key: str, value: str) -> None:
    set_settings(db_path, {key: value})


def set_settings(db_path: Path, settings: dict[str, str]) -> None:
    """Save one form's preferences in a single transaction."""
    if not settings:
        return
    with connect(db_path) as connection:
        connection.executemany(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            settings.items(),
        )


def add_cart_item(
    db_path: Path,
    *,
    title: str,
    issns: tuple[str, ...],
    publisher: str,
) -> None:
    primary = issns[0]
    payload = json.dumps(list(issns))
    with connect(db_path) as connection:
        connection.execute(
            """
            INSERT INTO cart_items (title, publisher, issns, primary_issn, added_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(primary_issn) DO UPDATE SET
                title = excluded.title,
                publisher = excluded.publisher,
                issns = excluded.issns
            """,
            (title, publisher, payload, primary, utcnow()),
        )


def list_cart(db_path: Path) -> list[CartItem]:
    with connect(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM cart_items ORDER BY added_at, id"
        ).fetchall()
    items: list[CartItem] = []
    for row in rows:
        stored = json.loads(row["issns"])
        items.append(
            CartItem(
                id=int(row["id"]),
                title=row["title"],
                publisher=row["publisher"],
                issns=tuple(str(issn) for issn in stored),
            )
        )
    return items


def remove_cart_item(db_path: Path, item_id: int) -> None:
    with connect(db_path) as connection:
        connection.execute("DELETE FROM cart_items WHERE id = ?", (item_id,))


def clear_cart(db_path: Path) -> None:
    with connect(db_path) as connection:
        connection.execute("DELETE FROM cart_items")


def list_journals_by_rank(db_path: Path) -> list[Journal]:
    with connect(db_path) as connection:
        return _ranked_journals(connection)


def _ranked_journals(connection: sqlite3.Connection) -> list[Journal]:
    rows = connection.execute(
        """
        SELECT * FROM journals
        WHERE subscribed = 1
        ORDER BY sort_rank IS NULL, sort_rank ASC, title COLLATE NOCASE
        """
    )
    return [_journal_from_row(row) for row in rows]


def ensure_custom_order(db_path: Path) -> None:
    """Give unranked subscribed journals a rank, using newest paper date."""
    with connect(db_path) as connection:
        journals = _ranked_journals(connection)
        unranked = [journal for journal in journals if journal.sort_rank is None]
        if not unranked:
            return
        latest = _latest_dates(connection)
        unranked.sort(key=lambda journal: journal.title.casefold())
        unranked.sort(key=lambda journal: latest.get(journal.id, ""), reverse=True)
        ranked = [journal.sort_rank for journal in journals if journal.sort_rank is not None]
        _save_ranks(connection, unranked, start=max(ranked, default=-1) + 1)


def _save_ranks(connection: sqlite3.Connection, journals: list[Journal], *, start: int = 0) -> None:
    changes = [
        (rank, journal.id)
        for rank, journal in enumerate(journals, start)
        if journal.sort_rank != rank
    ]
    if changes:
        connection.executemany("UPDATE journals SET sort_rank = ? WHERE id = ?", changes)


def set_journal_order(db_path: Path, journal_ids: list[int]) -> None:
    if not journal_ids:
        return
    with connect(db_path) as connection:
        remaining = {journal.id: journal for journal in _ranked_journals(connection)}
        ordered = []
        for journal_id in journal_ids:
            if journal_id in remaining:
                ordered.append(remaining.pop(journal_id))
        ordered.extend(remaining.values())
        _save_ranks(connection, ordered)


def move_journal(db_path: Path, journal_id: int, direction: int) -> None:
    if direction not in (-1, 1):
        return
    with connect(db_path) as connection:
        journals = _ranked_journals(connection)
        index = next((i for i, journal in enumerate(journals) if journal.id == journal_id), None)
        if index is None:
            return
        target = index + direction
        if not 0 <= target < len(journals):
            return
        journals[index], journals[target] = journals[target], journals[index]
        _save_ranks(connection, journals)


def _latest_dates(connection: sqlite3.Connection) -> dict[int, str]:
    rows = connection.execute(
        """
        SELECT journal_id, MAX(published_date) AS latest
        FROM papers
        WHERE published_date IS NOT NULL
        GROUP BY journal_id
        """
    )
    return {int(row["journal_id"]): str(row["latest"]) for row in rows}


def _like_term(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _journal_from_row(row: sqlite3.Row) -> Journal:
    stored = json.loads(row["issns"])
    issns = tuple(str(issn) for issn in stored)
    return Journal(
        id=int(row["id"]),
        title=row["title"],
        primary_issn=row["primary_issn"],
        issns=issns,
        publisher=row["publisher"],
        subscribed=bool(row["subscribed"]),
        last_checked_at=row["last_checked_at"],
        sort_rank=None if row["sort_rank"] is None else int(row["sort_rank"]),
    )
