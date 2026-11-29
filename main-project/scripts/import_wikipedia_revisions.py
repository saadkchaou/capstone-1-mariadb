"""Fetch public English Wikipedia revisions into a local JSON snapshot."""

import argparse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


WIKI = "https://en.wikipedia.org"
API = f"{WIKI}/w/api.php"
OUTPUT = Path(__file__).resolve().parents[1] / "data" / "wikipedia-revisions.json"
REVISION_LIMIT = 5
TIMEOUT_SECONDS = 20
MAX_ATTEMPTS = 3
TRANSIENT_HTTP = {429, 500, 502, 503, 504}
TRANSIENT_API = {"maxlag", "ratelimited", "readonly"}


class ImportFailure(Exception):
    """A request or response failure that can be reported to the user."""


def source_url(title, revision_ids, *, observe=False):
    params = {
        "action": "query",
        "prop": "revisions",
        "rvprop": "ids|timestamp|content|contentmodel",
        "rvslots": "main",
        "format": "json",
        "formatversion": 2,
        "maxlag": 5,
    }
    if revision_ids:
        params["revids"] = "|".join(map(str, revision_ids))
    else:
        params.update(titles=title, redirects=1, rvlimit=REVISION_LIMIT, rvdir="older")
        if observe:
            params.update(prop="info|revisions", curtimestamp=1)
    return f"{API}?{urlencode(params)}"


def retry_delay(retry_after, attempt):
    """Respect Retry-After (seconds or HTTP date) and back off at least 5 seconds."""
    delay = 5 * 2 ** (attempt - 1)
    if retry_after:
        try:
            requested_delay = int(retry_after)
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(retry_after)
                requested_delay = (retry_at - datetime.now(timezone.utc)).total_seconds()
            except (ValueError, TypeError, OverflowError):
                requested_delay = 0
        delay = max(delay, requested_delay)
    if delay > 60:
        raise ImportFailure("Wikipedia asked for a wait longer than 60 seconds. Try again later.")
    return delay


def fetch_json(url, user_agent):
    request = Request(url, headers={"User-Agent": user_agent, "Accept": "application/json"})
    for attempt in range(1, MAX_ATTEMPTS + 1):
        retry_after = None
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                retry_after = response.headers.get("Retry-After")
                body = json.load(response)
            if not isinstance(body, dict):
                raise ImportFailure("Wikipedia returned an unexpected JSON response.")
            if "error" not in body:
                return body
            error = body["error"]
            if not isinstance(error, dict):
                raise ImportFailure("Wikipedia returned an invalid API error response.")
            code = error.get("code")
            failure = f"MediaWiki API error {code}: {error.get('info', 'no details')}"
            if code not in TRANSIENT_API:
                raise ImportFailure(failure)
        except HTTPError as error:
            with error:
                retry_after = error.headers.get("Retry-After")
                failure = f"Wikipedia returned HTTP {error.code}: {error.reason}"
                if error.code not in TRANSIENT_HTTP:
                    raise ImportFailure(failure) from error
        except (URLError, OSError, HTTPException) as error:
            failure = f"Wikipedia request failed: {error}"
        except (ValueError, UnicodeError) as error:
            raise ImportFailure("Wikipedia returned invalid JSON.") from error

        if attempt == MAX_ATTEMPTS:
            raise ImportFailure(f"{failure} (after {attempt} attempts).")
        delay = retry_delay(retry_after, attempt)
        print(f"{failure}. Retrying in {delay:.1f}s.", file=sys.stderr)
        time.sleep(delay)


def single_page(body):
    query = body.get("query")
    if not isinstance(query, dict) or query.get("badrevids"):
        raise ImportFailure("The response has no article data or includes unavailable revision IDs.")
    pages = query.get("pages")
    if not isinstance(pages, list) or len(pages) != 1 or not isinstance(pages[0], dict):
        raise ImportFailure("Expected revisions from exactly one English Wikipedia article.")

    page = pages[0]
    page_id = page.get("pageid")
    title = page.get("title")
    if type(page_id) is not int or page_id <= 0 or not isinstance(title, str) or not title:
        raise ImportFailure("Wikipedia could not find the requested article.")
    return page


def parse_revisions(body, revision_ids=()):
    page = single_page(body)
    revisions = page.get("revisions")
    if not isinstance(revisions, list) or not 1 <= len(revisions) <= REVISION_LIMIT:
        raise ImportFailure("Expected between one and five revisions in the response.")
    if not revision_ids and len(revisions) < REVISION_LIMIT and "continue" in body:
        raise ImportFailure("Wikipedia returned a partial batch before reaching five revisions.")

    records = {}
    for revision in revisions:
        if not isinstance(revision, dict):
            raise ImportFailure("Wikipedia returned an invalid revision record.")
        revision_id = revision.get("revid")
        if type(revision_id) is not int or revision_id <= 0:
            raise ImportFailure("Wikipedia returned an invalid revision ID.")
        if revision_id in records:
            raise ImportFailure(f"Duplicate revision ID {revision_id} in the API response.")

        timestamp = revision.get("timestamp")
        try:
            if not isinstance(timestamp, str):
                raise ValueError("Expected a string")
            parsed = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ")
            if parsed.isoformat() + "Z" != timestamp:
                raise ValueError("Expected canonical UTC format")
        except ValueError as error:
            raise ImportFailure(f"Revision {revision_id} has an invalid UTC timestamp.") from error

        slots = revision.get("slots")
        main = slots.get("main") if isinstance(slots, dict) else None
        if not isinstance(main, dict) or not isinstance(main.get("content"), str):
            raise ImportFailure(f"Revision {revision_id} is missing main-slot content (possibly hidden).")
        if main.get("contentmodel") != "wikitext":
            raise ImportFailure(f"Revision {revision_id} does not contain main-slot wikitext.")
        records[revision_id] = {
            "revision_id": revision_id,
            "revision_timestamp_utc": timestamp,
            "content": main["content"],
            "revision_url": f"{WIKI}/w/index.php?oldid={revision_id}",
        }

    if revision_ids and records.keys() != set(revision_ids):
        raise ImportFailure("The API response did not match the requested revision IDs.")
    return {
        "page_id": page["pageid"],
        "title": page["title"],
        "revisions": [records[revision_id] for revision_id in (revision_ids or records)],
    }


def save_snapshot(snapshot, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                prefix=".wikipedia-", suffix=".json", delete=False) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(snapshot, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--title", help="English Wikipedia article title (default: Berlin)")
    target.add_argument("--revision-ids", nargs="+", type=int, help="Replay up to five IDs from one article")
    parser.add_argument("--user-agent", default=os.environ.get("WIKIPEDIA_USER_AGENT"),
                        help="Descriptive client/version and real contact, or set WIKIPEDIA_USER_AGENT")
    args = parser.parse_args()
    user_agent = (args.user_agent or "").strip()
    if not user_agent or not user_agent.isascii() or not user_agent.isprintable():
        parser.error("Provide a descriptive ASCII User-Agent with a real contact via --user-agent or WIKIPEDIA_USER_AGENT.")
    if args.title is not None and (not args.title.strip() or "|" in args.title):
        parser.error("--title must name exactly one article.")
    revision_ids = args.revision_ids or ()
    if revision_ids and (len(revision_ids) > REVISION_LIMIT
                         or len(set(revision_ids)) != len(revision_ids) or min(revision_ids) <= 0):
        parser.error("Provide one to five distinct positive revision IDs.")

    url = source_url((args.title or "Berlin").strip(), revision_ids)
    try:
        article = parse_revisions(fetch_json(url, user_agent), revision_ids)
        snapshot = {
            "schema_version": 1,
            "source_url": url,
            "retrieved_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            **article,
        }
        save_snapshot(snapshot, OUTPUT)
    except (ImportFailure, OSError) as error:
        print(f"Import failed: {error}\nSource URL: {url}", file=sys.stderr)
        return 1

    imported_ids = ", ".join(str(revision["revision_id"]) for revision in article["revisions"])
    print(f"Saved {len(article['revisions'])} revisions for {article['title']} (page {article['page_id']}).")
    print(f"Revision IDs: {imported_ids}\nSource URL: {url}\nJSON: {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
