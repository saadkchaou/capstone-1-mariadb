"""Import the latest five consecutive revisions of each new article in a title list."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from tempfile import mkdtemp
import time

import pymysql

from import_wikipedia_revisions import ImportFailure, fetch_json, parse_revisions, save_snapshot, single_page, source_url
from load_wikipedia_snapshot import ORIGINAL_BERLIN_PAGE, SnapshotError, database_config, format_utc, load_snapshot, parse_snapshot


PROJECT = Path(__file__).resolve().parents[1]
DEFAULT_TITLES = PROJECT / "wikipedia-articles.txt"
OUTPUT = PROJECT / "data" / "batch"
REQUEST_DELAY_SECONDS = 2
ALREADY_IMPORTED = "already imported / not refreshed"
BERLIN_RESERVED = "Berlin is reserved for the original verified snapshot. Use the documented Berlin replay."


def read_titles(path):
    titles = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        title = line.strip()
        if not title or title.startswith("#"):
            continue
        if "|" in title or len(title) > 255 or not title.isprintable():
            raise SnapshotError(f"Invalid article title in {path}. Use one title per line.")
        titles.append(title)
    if not titles:
        raise SnapshotError(f"No article titles found in {path}.")
    return titles


def snapshot_document(body, page, url):
    if "warnings" in body:
        raise ImportFailure("MediaWiki returned warnings for the revision request.")
    article = parse_revisions(body)
    return {
        "schema_version": 1,
        "source_url": url,
        "retrieved_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "api_observation": {
            "observed_at_utc": body.get("curtimestamp"),
            "latest_revision_id": page.get("lastrevid"),
            "parent_revision_ids": {str(item["revid"]): item.get("parentid") for item in page["revisions"]},
        },
        **article,
    }


def import_articles(titles, user_agent, config, output=OUTPUT):
    with pymysql.connect(**config) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT page_id, title FROM wikipedia_snapshot")
        imported = dict(cursor.fetchall())
    imported_titles = {title: page_id for page_id, title in imported.items()}

    requested = set()
    fetched = False
    run_directory = None
    for position, title in enumerate(titles, 1):
        report = {"requested_title": title}
        if title in imported_titles:
            yield {**report, "page_id": imported_titles[title], "status": ALREADY_IMPORTED}
            continue
        if title.casefold() == "berlin":
            yield {**report, "status": "skipped", "reason": BERLIN_RESERVED}
            continue
        if title in requested:
            yield {**report, "status": "skipped", "reason": "Repeated title in the input list."}
            continue
        requested.add(title)

        try:
            if fetched:
                time.sleep(REQUEST_DELAY_SECONDS)
            fetched = True
            url = source_url(title, (), observe=True)
            body = fetch_json(url, user_agent)
            page = single_page(body)
            page_id, resolved_title = page["pageid"], page["title"]
            report.update(page_id=page_id, title=resolved_title)

            if page_id in imported:
                yield {**report, "status": ALREADY_IMPORTED}
                continue
            if page_id == ORIGINAL_BERLIN_PAGE:
                yield {**report, "status": "skipped", "reason": BERLIN_RESERVED}
                continue
            namespace = page.get("ns")
            if type(namespace) is not int:
                raise ImportFailure("MediaWiki did not provide a valid page namespace.")
            if namespace != 0:
                yield {**report, "status": "skipped", "reason": "The title resolved outside the article namespace."}
                continue

            document = snapshot_document(body, page, url)
            snapshot = parse_snapshot(document)
            if run_directory is None:
                output.mkdir(parents=True, exist_ok=True)
                run_directory = Path(mkdtemp(prefix="run-", dir=output))
            path = run_directory / f"{position:02d}-{page_id}.json"
            save_snapshot(document, path)
            report["snapshot"] = str(path)

            with pymysql.connect(**config) as connection:
                result = load_snapshot(connection, snapshot, skip_existing=True)
            imported[page_id] = resolved_title
            imported_titles[resolved_title] = page_id
            if result.get("already_imported"):
                yield {**report, "status": ALREADY_IMPORTED}
            else:
                yield {
                    **report, "status": "inserted",
                    "revision_ids": [revision.revision_id for revision in snapshot.revisions],
                    "coverage_start_utc": format_utc(snapshot.revisions[0].timestamp),
                    "coverage_end_utc": format_utc(snapshot.revisions[-1].valid_to),
                }
        except (ImportFailure, SnapshotError, OSError, pymysql.MySQLError) as error:
            yield {**report, "status": "failed", "reason": str(error)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--titles", type=Path, default=DEFAULT_TITLES, help="UTF-8 file with one English article title per line")
    parser.add_argument("--user-agent", default=os.environ.get("WIKIPEDIA_USER_AGENT"),
                        help="Descriptive client/version and real contact, or set WIKIPEDIA_USER_AGENT")
    args = parser.parse_args()
    user_agent = (args.user_agent or "").strip()
    if not user_agent or not user_agent.isascii() or not user_agent.isprintable():
        parser.error("Provide a descriptive ASCII User-Agent with a real contact via --user-agent or WIKIPEDIA_USER_AGENT.")

    statuses = {"inserted": "inserted", ALREADY_IMPORTED: "already_imported", "skipped": "skipped", "failed": "failed"}
    counts = dict.fromkeys(statuses.values(), 0)
    try:
        for report in import_articles(read_titles(args.titles), user_agent, database_config()):
            counts[statuses[report["status"]]] += 1
            print(json.dumps(report), flush=True)
    except (SnapshotError, OSError, pymysql.MySQLError) as error:
        print(f"Batch could not start: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"summary": counts}))
    return int(counts["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
