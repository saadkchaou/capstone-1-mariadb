"""Local, read-only browser interface for the Wikipedia revision archive."""

from pathlib import Path

from flask import Flask, render_template, request
import mwparserfromhell
import pymysql

from import_wikipedia_revisions import WIKI
from load_wikipedia_snapshot import SnapshotError, database_config, find_revision, format_utc, positive_id, utc_datetime


PROJECT = Path(__file__).resolve().parents[1]


def stored_articles(connection):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT page_id, title, coverage_start_utc, coverage_end_utc "
            "FROM wikipedia_snapshot ORDER BY title, page_id"
        )
        return [
            {"page_id": page_id, "title": title, "start": format_utc(start), "end": format_utc(end)}
            for page_id, title, start, end in cursor.fetchall()
        ]


def lookup_inputs():
    page_id = request.args.get("page_id", "")
    if len(page_id) > 20 or not page_id.isascii() or not page_id.isdecimal():
        raise SnapshotError("Choose an article from the list.")
    try:
        page_id = positive_id(int(page_id), "Article ID")
    except SnapshotError as error:
        raise SnapshotError("Choose an article from the list.") from error

    date = request.args.get("at", "")
    if len(date) == 16:  # Browsers omit the seconds when they are zero.
        date += ":00"
    try:
        return page_id, utc_datetime(date + "Z", "Lookup time")
    except SnapshotError as error:
        raise SnapshotError("Enter a valid date and time in UTC.") from error


def lead_excerpt(content):
    lead = mwparserfromhell.parse(content).get_sections(include_lead=True)[0]
    for tag in lead.filter_tags(recursive=False):
        if str(tag.tag).casefold() in {"ref", "gallery"}:
            lead.remove(tag)
    for link in lead.filter_wikilinks(recursive=False):
        if str(link.title).split(":", 1)[0].casefold() in {"file", "image", "category"}:
            lead.remove(link)

    paragraphs = [" ".join(line.split()) for line in lead.strip_code().split("\n\n")]
    text = "\n\n".join(filter(None, paragraphs))
    if len(text) > 1600:
        text = text[:1599].rsplit(maxsplit=1)[0].rstrip() + "…"
    return text.split("\n\n") if text else []


def create_app():
    app = Flask(__name__, template_folder=PROJECT / "templates", static_folder=PROJECT / "static")
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]

    @app.template_filter("utc_label")
    def utc_label(timestamp):
        return timestamp.removesuffix("Z").replace("T", " ")

    @app.after_request
    def response_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; script-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/")
    def index():
        articles = []
        selected = None
        revision = None
        state = "ready"
        message = None
        status = 200
        submitted = "page_id" in request.args or "at" in request.args
        date = request.args.get("at", "")[:32]

        try:
            with pymysql.connect(**database_config()) as connection:
                articles = stored_articles(connection)
                if submitted:
                    selected_id = request.args.get("page_id", "")
                    selected = next((article for article in articles if str(article["page_id"]) == selected_id), None)
                    try:
                        page_id, source_at = lookup_inputs()
                    except SnapshotError as error:
                        state, message, status = "invalid", str(error), 400
                    else:
                        if selected is None:
                            state, status = "missing", 404
                        else:
                            result = find_revision(connection, page_id=page_id, title=None, source_at=source_at)
                            if result["status"] == "found":
                                revision = result
                                state = "found"
                            elif "reason" in result:
                                state, status = "missing", 404
                            else:
                                state = "outside"
                elif articles:
                    selected = articles[0]
                    date = selected["start"].removesuffix("Z")
                else:
                    state = "empty"
        except (pymysql.MySQLError, SnapshotError) as error:
            app.logger.warning("Wikipedia archive query unavailable (%s)", type(error).__name__)
            state, status = "unavailable", 503

        excerpt, permalink = [], None
        if revision is not None:
            excerpt = lead_excerpt(revision["content"])
            # Construct the link from a fixed HTTPS origin and the numeric revision ID.
            permalink = f"{WIKI}/w/index.php?oldid={int(revision['revision_id'])}"

        return render_template(
            "time_machine.html", articles=articles, selected=selected, date=date, state=state,
            message=message, revision=revision, excerpt=excerpt, permalink=permalink,
        ), status

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
