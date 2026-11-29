from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import import_wikipedia_revisions as importer


def sample_revision(revision_id=101, timestamp="2025-01-02T03:04:05Z"):
    return {
        "revid": revision_id,
        "timestamp": timestamp,
        "slots": {"main": {"contentmodel": "wikitext", "content": "'''Example'''\nCafé"}},
    }


def sample_response(*revisions):
    return {"query": {"pages": [{"pageid": 10, "title": "Example", "revisions": list(revisions)}]}}


def mock_http_response(body, headers=None):
    response = BytesIO(json.dumps(body).encode("utf-8"))
    response.headers = headers or {}
    return response


class RevisionParsingTests(unittest.TestCase):
    def test_parse_main_slot_wikitext(self):
        parsed = importer.parse_revisions(sample_response(sample_revision()))
        self.assertEqual(parsed["page_id"], 10)
        self.assertEqual(parsed["title"], "Example")
        self.assertEqual(parsed["revisions"], [{
            "revision_id": 101,
            "revision_timestamp_utc": "2025-01-02T03:04:05Z",
            "content": "'''Example'''\nCafé",
            "revision_url": "https://en.wikipedia.org/w/index.php?oldid=101",
        }])

    def test_latest_batch_keeps_api_order(self):
        ids = [105, 104, 103, 102, 101]
        body = sample_response(*(sample_revision(revision_id) for revision_id in ids))
        body["continue"] = {"rvcontinue": "mock"}
        result = importer.parse_revisions(body)
        self.assertEqual([revision["revision_id"] for revision in result["revisions"]], ids)

    def test_replay_preserves_requested_order(self):
        body = sample_response(sample_revision(101), sample_revision(102))
        result = importer.parse_revisions(body, [102, 101])
        self.assertEqual([revision["revision_id"] for revision in result["revisions"]], [102, 101])
        with self.assertRaisesRegex(importer.ImportFailure, "did not match"):
            importer.parse_revisions(body, [101, 103])

    def test_missing_content_is_reported(self):
        revision = sample_revision()
        del revision["slots"]["main"]["content"]
        with self.assertRaisesRegex(importer.ImportFailure, "Revision 101 is missing main-slot content"):
            importer.parse_revisions(sample_response(revision))

    def test_empty_content_is_preserved(self):
        revision = sample_revision()
        revision["slots"]["main"]["content"] = ""
        self.assertEqual(importer.parse_revisions(sample_response(revision))["revisions"][0]["content"], "")

    def test_rejects_invalid_and_non_utc_timestamps(self):
        for timestamp in (None, "2025-02-30T03:04:05Z", "2025-01-02T03:04:05", "2025-01-02T03:04:05+01:00"):
            with self.subTest(timestamp=timestamp):
                with self.assertRaisesRegex(importer.ImportFailure, "invalid UTC timestamp"):
                    importer.parse_revisions(sample_response(sample_revision(timestamp=timestamp)))

    def test_duplicate_revision_ids_are_rejected(self):
        with self.assertRaisesRegex(importer.ImportFailure, "Duplicate revision ID 101"):
            importer.parse_revisions(sample_response(sample_revision(), sample_revision()))


class RequestTests(unittest.TestCase):
    def test_query_parameters(self):
        params = parse_qs(urlsplit(importer.source_url("Berlin", [])).query)
        self.assertEqual(params["titles"], ["Berlin"])
        self.assertEqual(params["rvlimit"], ["5"])
        self.assertEqual(params["rvdir"], ["older"])
        self.assertEqual(params["rvslots"], ["main"])
        self.assertEqual(params["formatversion"], ["2"])
        self.assertEqual(params["rvprop"], ["ids|timestamp|content|contentmodel"])
        self.assertEqual(params["maxlag"], ["5"])
        pinned_params = parse_qs(urlsplit(importer.source_url("Berlin", [102, 101])).query)
        self.assertEqual(pinned_params["revids"], ["102|101"])
        self.assertNotIn("titles", pinned_params)
        self.assertNotIn("rvlimit", pinned_params)

    @patch.object(importer, "urlopen")
    def test_permanent_api_error_does_not_retry(self, open_url):
        open_url.return_value = mock_http_response({"error": {"code": "badvalue", "info": "Invalid input"}})
        with self.assertRaisesRegex(importer.ImportFailure, "badvalue: Invalid input"):
            importer.fetch_json(importer.API, "Example/1.0 (example.org)")
        open_url.assert_called_once()

    @patch.object(importer.time, "sleep")
    @patch.object(importer, "urlopen")
    def test_maxlag_and_http_throttling_retry(self, open_url, sleep):
        body = sample_response(sample_revision())
        open_url.side_effect = [
            mock_http_response({"error": {"code": "maxlag"}}, {"Retry-After": "7"}),
            HTTPError(importer.API, 429, "Throttled", {"Retry-After": "2"}, BytesIO()),
            mock_http_response(body),
        ]
        with redirect_stderr(StringIO()):
            self.assertEqual(importer.fetch_json(importer.API, "Example/1.0 (example.org)"), body)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [7, 10])
        self.assertEqual(open_url.call_args.kwargs["timeout"], 20)
        self.assertEqual(open_url.call_args.args[0].get_header("User-agent"), "Example/1.0 (example.org)")

    @patch.object(importer, "urlopen", return_value=BytesIO(b"not JSON"))
    def test_invalid_json_is_reported(self, open_url):
        open_url.return_value.headers = {}
        with self.assertRaisesRegex(importer.ImportFailure, "invalid JSON"):
            importer.fetch_json(importer.API, "Example/1.0 (example.org)")
        open_url.assert_called_once()

    def test_main_saves_snapshot_and_reports_provenance(self):
        with TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "wikipedia-revisions.json"
            stdout = StringIO()
            with patch.object(sys, "argv", ["importer", "--user-agent", "Example/1 (example.org)"]), \
                    patch.object(importer, "OUTPUT", output), \
                    patch.object(importer, "urlopen", return_value=mock_http_response(sample_response(sample_revision()))), \
                    redirect_stdout(stdout):
                self.assertEqual(importer.main(), 0)
            snapshot = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(snapshot["schema_version"], 1)
            self.assertIn("titles=Berlin", snapshot["source_url"])
            self.assertTrue(snapshot["retrieved_at_utc"].endswith("Z"))
            self.assertEqual(snapshot["revisions"][0]["content"], "'''Example'''\nCafé")
            self.assertIn("Revision IDs: 101", stdout.getvalue())
            self.assertIn(snapshot["source_url"], stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
