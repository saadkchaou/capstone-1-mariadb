from datetime import datetime
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import wikipedia_time_machine as web


class WikipediaTimeMachineTests(unittest.TestCase):
    def setUp(self):
        self.app = web.create_app()
        self.app.testing = True
        self.client = self.app.test_client()
        self.start = datetime(2025, 1, 1, 10, 25, 0)
        self.boundary = datetime(2025, 1, 2, 14, 12, 34)
        self.end = datetime(2025, 1, 3, 10, 0, 0)
        self.connection = MagicMock()
        self.connection.__enter__.return_value = self.connection
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.cursor.fetchall.return_value = [
            (21, "Berlin", self.start, self.end),
            (22, "Bremen", self.start, self.end),
        ]

        def simulated_revision():
            source_at, _, _, _, page_id = self.cursor.execute.call_args.args[1]
            title = {21: "Berlin", 22: "Bremen"}[page_id]
            if not self.start <= source_at < self.end:
                return page_id, title, self.start, self.end, None, None, None, None
            if source_at < self.boundary:
                return (page_id, title, self.start, self.end, 41, self.start,
                        "'''Old lead''' has [[Wiki link|readable text]].", "https://en.wikipedia.org/w/index.php?oldid=41")
            return (page_id, title, self.start, self.end, 42, self.boundary,
                    "'''New lead''' has readable text.", "https://en.wikipedia.org/w/index.php?oldid=42")

        self.cursor.fetchone.side_effect = simulated_revision
        self.enterContext(patch.object(web, "database_config", return_value={"charset": "utf8mb4"}))
        self.connect = self.enterContext(patch.object(web.pymysql, "connect", return_value=self.connection))

    def lookup(self, at="2025-01-02T14:12:34", page_id="21"):
        return self.client.get("/", query_string={"page_id": page_id, "at": at})

    def test_homepage_lists_stored_articles_and_coverage(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"<h1>Wikipedia Time Machine</h1>", response.data)
        self.assertIn(b">Berlin</option>", response.data)
        self.assertIn(b">Bremen</option>", response.data)
        self.assertIn(b"Date and time (UTC)", response.data)
        self.assertIn(b'2025-01-03T10:00:00Z', response.data)
        self.assertIn(b'Until (exclusive)', response.data)
        self.assertIn(b'step="1"', response.data)
        self.cursor.fetchone.assert_not_called()
        self.connection.__exit__.assert_called_once()

    def test_article_selection_uses_bound_page_id(self):
        response = self.lookup(page_id="22")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'<h2 id="article-heading">Bremen</h2>', response.data)
        self.assertIn(b'selected>Bremen</option>', response.data)
        self.assertEqual(self.cursor.execute.call_args.args[1], (self.boundary,) * 4 + (22,))

    def test_requests_between_edits_show_the_historical_revision(self):
        response = self.lookup(at="2025-01-01T18:00")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Old lead has readable text.", response.data)
        self.assertIn(b"oldid=41", response.data)
        self.assertIn(b"2025-01-01 10:25:00 UTC", response.data)
        self.assertIn(b"Inspect full raw wikitext", response.data)
        self.assertNotIn(b"oldid=42", response.data)
        self.assertEqual(self.cursor.execute.call_args.args[1][0], datetime(2025, 1, 1, 18))

    def test_boundary_has_second_precision(self):
        self.assertIn(b"oldid=41", self.lookup(at="2025-01-02T14:12:33").data)
        response = self.lookup()
        self.assertIn(b"oldid=42", response.data)
        self.assertIn(b"New lead has readable text.", response.data)
        self.assertEqual(self.cursor.execute.call_args.args[1][0], self.boundary)

    def test_outside_coverage_never_displays_a_revision(self):
        for at in ("2025-01-01T10:24:59", "2025-01-03T10:00:00", "2025-01-05T10:00:00"):
            with self.subTest(at=at):
                response = self.lookup(at=at)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Outside known coverage", response.data)
                self.assertIn(b"2025-01-03 10:00:00 UTC", response.data)
                self.assertNotIn(b"oldid=", response.data)
                self.assertNotIn(b"Inspect full raw wikitext", response.data)

    def test_invalid_date_is_reported_without_lookup(self):
        for date in ("2025-02-30T00:00", "2025-01-02T14:12:34+01:00", ""):
            with self.subTest(date=date):
                response = self.lookup(at=date)
                self.assertEqual(response.status_code, 400)
                self.assertIn(b"Enter a valid date and time in UTC", response.data)
        self.cursor.fetchone.assert_not_called()

    def test_missing_article_is_reported(self):
        response = self.lookup(page_id="999")
        self.assertEqual(response.status_code, 404)
        self.assertIn(b"Article unavailable", response.data)
        self.cursor.fetchone.assert_not_called()

    def test_empty_archive_is_reported(self):
        self.cursor.fetchall.return_value = []
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"No articles imported", response.data)
        self.assertIn(b"<button type=\"submit\" disabled>", response.data)

    def test_connection_failure_does_not_expose_details(self):
        self.connect.side_effect = web.pymysql.OperationalError("internal connection details")
        with self.assertLogs(self.app.logger, level="WARNING"):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"Database unavailable", response.data)
        self.assertNotIn(b"internal connection details", response.data)

    def test_query_failure_closes_the_connection(self):
        self.cursor.fetchall.side_effect = web.pymysql.ProgrammingError("internal query details")
        with self.assertLogs(self.app.logger, level="WARNING"):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 503)
        self.connection.__exit__.assert_called_once()

    def test_jinja_escapes_article_content_and_links_use_trusted_origin(self):
        self.cursor.fetchone.side_effect = None
        self.cursor.fetchone.return_value = (
            21, "<img src=x>", self.start, self.end, 42, self.boundary,
            "<script>alert(1)</script> &lt;b&gt; café", "javascript:alert(1)",
        )
        response = self.lookup()
        html = response.get_data(as_text=True)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("&lt;img src=x&gt;", html)
        self.assertIn("café", html)
        self.assertNotIn("<script>alert(1)", html)
        self.assertNotIn("javascript:alert(1)", html)
        self.assertIn('href="https://en.wikipedia.org/w/index.php?oldid=42"', html)
        self.assertIn("default-src 'none'", response.headers["Content-Security-Policy"])

    def test_untrusted_request_values_cannot_change_sql_or_markup(self):
        self.assertEqual(self.lookup(page_id="21 OR 1=1").status_code, 400)
        response = self.lookup(at='"><svg onload=alert(1)>')
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"&lt;svg", response.data)
        self.assertNotIn(b"<svg", response.data)
        self.cursor.fetchone.assert_not_called()

    def test_rejects_untrusted_host(self):
        response = self.client.get("/", headers={"Host": "example.test"})
        self.assertEqual(response.status_code, 400)
        self.connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
