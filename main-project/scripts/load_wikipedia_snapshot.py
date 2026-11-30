"""Load one five-revision Wikipedia snapshot per page and query its source timeline."""

import argparse
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit

from import_wikipedia_revisions import API, OUTPUT, REVISION_LIMIT, WIKI, source_url


ORIGINAL_BERLIN_PAGE = 3354
ORIGINAL_BERLIN_TIMESTAMPS = {
    1388584169: "2026-11-28T22:37:13Z",
    1388160880: "2026-11-26T21:23:49Z",
    1388037347: "2026-11-26T11:23:36Z",
    1387871196: "2026-11-25T20:43:34Z",
    1386445498: "2026-11-18T16:12:32Z",
}
# The original latest-revisions lookup observed this set. Replaying IDs cannot extend it.
ORIGINAL_BERLIN_CUTOFF = datetime(2026, 11, 29, 16, 42, 30)
MAX_UINT64 = 2**64 - 1


class SnapshotError(ValueError):
    """Invalid input or an unsupported change to a page snapshot."""


@dataclass(frozen=True)
class Revision:
    revision_id: int
    timestamp: datetime
    content: str
    url: str
    valid_to: datetime


@dataclass(frozen=True)
class Snapshot:
    page_id: int
    title: str
    source_url: str
    retrieved_at: datetime
    revisions: tuple[Revision, ...]


def positive_id(value, field):
    if type(value) is not int or not 1 <= value <= MAX_UINT64:
        raise SnapshotError(f"{field} must be a positive unsigned 64-bit integer.")
    return value


def utc_datetime(value, field, *, fractional=False):
    """Parse explicit UTC to a naive datetime for MariaDB's UTC DATETIME columns."""
    pattern = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    pattern += r"(?:\.[0-9]{1,6})?Z" if fractional else "Z"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise SnapshotError(f"{field} must be an ISO 8601 UTC timestamp ending in Z.")
    try:
        timestamp = datetime.fromisoformat(value[:-1])
    except ValueError as error:
        raise SnapshotError(f"{field} is not a valid UTC date and time.") from error
    if timestamp.year < 1000:
        raise SnapshotError(f"{field} is earlier than the MariaDB DATETIME range.")
    return timestamp


def observed_cutoff(observation, timestamps, retrieved_at):
    if not isinstance(observation, dict):
        raise SnapshotError("The observed API request requires coverage and parent-revision evidence.")
    observed_at = utc_datetime(observation.get("observed_at_utc"), "API observation time")
    # The timestamp strings are canonical UTC and can be sorted chronologically.
    oldest_first = sorted(timestamps, key=timestamps.__getitem__)
    if positive_id(observation.get("latest_revision_id"), "API latest revision ID") != oldest_first[-1]:
        raise SnapshotError("The newest returned revision does not match the API's latest revision ID.")
    parents = observation.get("parent_revision_ids")
    if not isinstance(parents, dict) or parents.keys() != {str(revision_id) for revision_id in oldest_first}:
        raise SnapshotError("Expected an API parent revision ID for every returned revision.")
    oldest_parent = parents[str(oldest_first[0])]
    if type(oldest_parent) is not int or not 0 <= oldest_parent <= MAX_UINT64 or oldest_parent in timestamps:
        raise SnapshotError("The oldest revision has an invalid parent revision ID.")
    for parent, child in zip(oldest_first, oldest_first[1:]):
        if positive_id(parents[str(child)], f"Revision {child} parent ID") != parent:
            raise SnapshotError("Wikipedia returned a non-consecutive revision sequence.")
    return min(observed_at, retrieved_at)


def source_cutoff(url, page_id, timestamps, retrieved_at, observation=None):
    if not isinstance(url, str) or len(url) > 2048 or not url.isascii() or not url.isprintable():
        raise SnapshotError("source_url must be the English Wikipedia API request URL.")
    try:
        parts = urlsplit(url)
        params = parse_qs(parts.query, keep_blank_values=True, strict_parsing=True)
    except ValueError as error:
        raise SnapshotError("source_url is not a valid API request URL.") from error
    if parts._replace(query="").geturl() != API:
        raise SnapshotError("source_url must use the English Wikipedia Action API endpoint.")

    original_berlin = page_id == ORIGINAL_BERLIN_PAGE and timestamps.keys() == ORIGINAL_BERLIN_TIMESTAMPS.keys()
    if original_berlin and timestamps != ORIGINAL_BERLIN_TIMESTAMPS:
        raise SnapshotError("Original Berlin revision timestamps differ from the verified metadata.")

    cutoff = retrieved_at
    if "revids" in params:
        requested = params["revids"][0].split("|")
        if not original_berlin or sorted(requested) != sorted(map(str, timestamps)):
            raise SnapshotError("Pinned snapshots are supported only for the five verified consecutive Berlin revision IDs.")
        expected_url = source_url("", requested)
    else:
        requested_title = params.get("titles", [""])[0]
        if not requested_title.strip() or "|" in requested_title:
            raise SnapshotError("source_url must request the latest revisions for a single article.")
        expected_url = source_url(requested_title, (), observe="curtimestamp" in params)
    if params != parse_qs(urlsplit(expected_url).query):
        raise SnapshotError("source_url does not match a supported five-revision importer request.")

    if "curtimestamp" in params:
        cutoff = observed_cutoff(observation, timestamps, retrieved_at)
    return min(cutoff, ORIGINAL_BERLIN_CUTOFF) if original_berlin else cutoff


def parse_snapshot(body):
    if not isinstance(body, dict) or type(body.get("schema_version")) is not int or body["schema_version"] != 1:
        raise SnapshotError("Expected a JSON object with schema_version 1.")
    page_id = positive_id(body.get("page_id"), "page_id")
    title = body.get("title")
    if not isinstance(title, str) or not title.strip() or len(title) > 255 or not title.isprintable():
        raise SnapshotError("title must contain 1 to 255 printable characters.")
    retrieved_at = utc_datetime(body.get("retrieved_at_utc"), "retrieved_at_utc")
    entries = body.get("revisions")
    if not isinstance(entries, list) or len(entries) != REVISION_LIMIT:
        raise SnapshotError("A complete five-revision snapshot is required. Partial imports are unsupported.")

    rows = []
    timestamps = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise SnapshotError("Each revision must be a JSON object.")
        revision_id = positive_id(entry.get("revision_id"), "revision_id")
        if revision_id in timestamps:
            raise SnapshotError(f"Duplicate revision ID {revision_id}.")
        timestamp_text = entry.get("revision_timestamp_utc")
        timestamp = utc_datetime(timestamp_text, f"Revision {revision_id} timestamp")
        timestamps[revision_id] = timestamp_text
        content = entry.get("content")
        if not isinstance(content, str):
            raise SnapshotError(f"Revision {revision_id} must include a wikitext string.")
        try:
            content.encode("utf-8")
        except UnicodeEncodeError as error:
            raise SnapshotError(f"Revision {revision_id} contains invalid Unicode.") from error
        url = entry.get("revision_url")
        if url != f"{WIKI}/w/index.php?oldid={revision_id}":
            raise SnapshotError(f"Revision {revision_id} has an invalid permanent revision URL.")
        rows.append((timestamp, revision_id, content, url))

    rows.sort()
    starts = [row[0] for row in rows]
    if len(set(starts)) != REVISION_LIMIT:
        raise SnapshotError("Same-second revisions are unsupported because their validity cannot be inferred.")
    url = body.get("source_url")
    cutoff = source_cutoff(url, page_id, timestamps, retrieved_at, body.get("api_observation"))
    if cutoff <= starts[-1]:
        raise SnapshotError("The coverage end must be later than the newest revision timestamp.")

    revisions = tuple(
        Revision(revision_id, timestamp, content, revision_url, end)
        for (timestamp, revision_id, content, revision_url), end in zip(rows, starts[1:] + [cutoff])
    )
    return Snapshot(page_id, title, url, retrieved_at, revisions)


def revision_rows(snapshot):
    return [
        (rev.revision_id, snapshot.page_id, rev.timestamp, rev.content, rev.url, rev.timestamp, rev.valid_to)
        for rev in snapshot.revisions
    ]


def load_snapshot(connection, snapshot, *, skip_existing=False):
    rows = revision_rows(snapshot)
    coverage = (snapshot.revisions[0].timestamp, snapshot.revisions[-1].valid_to)
    connection.begin()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT title, coverage_start_utc, coverage_end_utc FROM wikipedia_snapshot "
                "WHERE page_id = %s FOR UPDATE", (snapshot.page_id,)
            )
            existing = cursor.fetchone()
            if existing is None:
                cursor.execute(
                    "INSERT INTO wikipedia_snapshot (page_id, title, schema_version, source_url, retrieved_at_utc, "
                    "coverage_start_utc, coverage_end_utc) VALUES (%s, %s, 1, %s, %s, %s, %s)",
                    (snapshot.page_id, snapshot.title, snapshot.source_url, snapshot.retrieved_at, *coverage),
                )
                cursor.executemany(
                    "INSERT INTO wikipedia_revision (revision_id, page_id, revision_timestamp_utc, content, "
                    "revision_url, valid_from_utc, valid_to_utc) VALUES (%s, %s, %s, %s, %s, %s, %s)", rows
                )
                result = {"inserted": len(rows), "unchanged": 0, "rejected": 0}
            elif skip_existing:
                result = {"inserted": 0, "unchanged": 0, "rejected": 0, "already_imported": True}
            else:
                cursor.execute(
                    "SELECT revision_id, page_id, revision_timestamp_utc, content, revision_url, "
                    "valid_from_utc, valid_to_utc FROM wikipedia_revision WHERE page_id = %s "
                    "ORDER BY valid_from_utc FOR UPDATE", (snapshot.page_id,)
                )
                if existing != (snapshot.title, *coverage) or list(cursor.fetchall()) != rows:
                    raise SnapshotError("Page already has a different snapshot. Refresh and partial replacement are unsupported.")
                result = {"inserted": 0, "unchanged": len(rows), "rejected": 0}
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return result


def format_utc(timestamp):
    return timestamp.isoformat() + "Z"


def find_revision(connection, *, page_id, title, source_at):
    # Only this fixed column name is interpolated. The inputs are bound parameters.
    selector, value = ("page_id", page_id) if page_id is not None else ("title", title)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT s.page_id, s.title, s.coverage_start_utc, s.coverage_end_utc, "
            "r.revision_id, r.revision_timestamp_utc, r.content, r.revision_url "
            "FROM wikipedia_snapshot AS s LEFT JOIN wikipedia_revision AS r ON r.page_id = s.page_id "
            "AND s.coverage_start_utc <= %s AND %s < s.coverage_end_utc "
            "AND r.valid_from_utc <= %s AND %s < r.valid_to_utc "
            f"WHERE s.{selector} = %s", (source_at, source_at, source_at, source_at, value)
        )
        row = cursor.fetchone()
    result = {"status": "outside known coverage", "requested_at_utc": format_utc(source_at)}
    if row is None:
        return {**result, "reason": "page has no imported snapshot"}

    found_page, found_title, start, end, revision_id, timestamp, content, url = row
    result.update(page_id=found_page, title=found_title,
                  coverage_start_utc=format_utc(start), coverage_end_utc=format_utc(end))
    if revision_id is not None:
        result.update(status="found", revision_id=revision_id, revision_timestamp_utc=format_utc(timestamp),
                      content=content, revision_url=url)
    return result


def database_config():
    user = os.environ.get("WIKIPEDIA_DB_USER")
    if not user or "WIKIPEDIA_DB_PASSWORD" not in os.environ:
        raise SnapshotError("Set WIKIPEDIA_DB_USER and WIKIPEDIA_DB_PASSWORD before connecting.")
    try:
        port = int(os.environ.get("WIKIPEDIA_DB_PORT", "3306"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError as error:
        raise SnapshotError("WIKIPEDIA_DB_PORT must be an integer from 1 to 65535.") from error
    return {
        "host": os.environ.get("WIKIPEDIA_DB_HOST", "127.0.0.1"),
        "port": port,
        "user": user,
        "password": os.environ["WIKIPEDIA_DB_PASSWORD"],
        "database": "capstone_main",
        "charset": "utf8mb4",
        "autocommit": True,
        "connect_timeout": 10,
        "init_command": "SET SESSION time_zone = '+00:00'",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    loader = commands.add_parser("load", help="Validate and import a complete snapshot")
    loader.add_argument("--input", type=Path, default=OUTPUT, help="Input JSON path (defaults to the importer output)")
    query = commands.add_parser("query", help="Look up a revision at a Wikipedia UTC time")
    page = query.add_mutually_exclusive_group(required=True)
    page.add_argument("--page-id", type=int)
    page.add_argument("--title", help="Exact imported title")
    query.add_argument("--at", required=True, help="ISO 8601 UTC timestamp ending in Z")
    args = parser.parse_args()

    rejected = None
    try:
        if args.command == "load":
            body = json.loads(args.input.read_text(encoding="utf-8"))
            if isinstance(body, dict) and isinstance(body.get("revisions"), list):
                rejected = len(body["revisions"])
            snapshot = parse_snapshot(body)
        else:
            source_at = utc_datetime(args.at, "--at", fractional=True)
            if args.page_id is not None:
                positive_id(args.page_id, "--page-id")
            elif not args.title.strip():
                raise SnapshotError("--title cannot be blank.")

        config = database_config()
        try:
            import pymysql
        except ImportError as error:
            raise SnapshotError("Install PyMySQL with: py -m pip install -r main-project/requirements.txt") from error
        try:
            with pymysql.connect(**config) as connection:
                if args.command == "load":
                    result = {"page_id": snapshot.page_id, **load_snapshot(connection, snapshot)}
                else:
                    result = find_revision(connection, page_id=args.page_id, title=args.title, source_at=source_at)
        except pymysql.MySQLError as error:
            raise SnapshotError(f"MariaDB error: {error}") from error
    except (ValueError, OSError) as error:
        if args.command == "load":
            print(json.dumps({"inserted": 0, "unchanged": 0, "rejected": rejected, "error": str(error)}), file=sys.stderr)
        else:
            print(f"Query failed: {error}", file=sys.stderr)
        return 1

    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
