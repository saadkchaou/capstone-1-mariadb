from datetime import datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import import_wikipedia_batch as batch
from load_wikipedia_snapshot import find_revision, load_snapshot, parse_snapshot


def api_response(page_id=1001, title="Vienna"):
    """A synthetic MediaWiki response with newest-first consecutive revisions."""
    revisions = [
        {
            "revid": page_id * 10 + day,
            "parentid": page_id * 10 + day - 1,
            "timestamp": f"2025-01-0{day}T00:00:00Z",
            "slots": {"main": {"contentmodel": "wikitext", "content": f"'''Revision {day}''' — café"}},
        }
        for day in range(5, 0, -1)
    ]
    return {
        "curtimestamp": "2025-01-06T12:00:00Z",
        "continue": {"rvcontinue": "older-revisions-exist"},
        "query": {"pages": [{"pageid": page_id, "title": title, "ns": 0,
                             "lastrevid": revisions[0]["revid"], "revisions": revisions}]},
    }


class BatchImportTests(unittest.TestCase):
    def setUp(self):
        self.output = Path(self.enterContext(TemporaryDirectory()))
        self.connection = MagicMock()
        self.connection.__enter__.return_value = self.connection
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.cursor.fetchone.return_value = None
        self.known_pages = {3354: "Berlin"}
        self.cursor.fetchall.side_effect = lambda: list(self.known_pages.items())
        self.connect = self.enterContext(patch.object(batch.pymysql, "connect", return_value=self.connection))
        self.fetch = self.enterContext(patch.object(batch, "fetch_json", return_value=api_response()))
        self.sleep = self.enterContext(patch.object(batch.time, "sleep"))
        self.loader = self.enterContext(patch.object(batch, "load_snapshot", wraps=load_snapshot))

    def run_batch(self, *titles):
        return list(batch.import_articles(titles, "Example/1.0 (example.org)", {}, self.output))

    def test_new_article_is_inserted_with_observed_intervals_and_provenance(self):
        report, = self.run_batch("Vienna")
        self.assertEqual(report["status"], "inserted")
        self.assertEqual(report["revision_ids"], list(range(10011, 10016)))
        self.assertEqual(report["coverage_start_utc"], "2025-01-01T00:00:00Z")
        self.assertEqual(report["coverage_end_utc"], "2025-01-06T12:00:00Z")
        path = Path(report["snapshot"])
        self.assertEqual(path.parent.parent, self.output)
        document = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(document["api_observation"]["parent_revision_ids"]["10015"], 10014)
        self.assertEqual(document["source_url"], self.fetch.call_args.args[0])
        self.assertIn("prop=info%7Crevisions", document["source_url"])
        self.assertIn("curtimestamp=1", document["source_url"])
        self.assertIn("maxlag=5", document["source_url"])
        snapshot = parse_snapshot(document)
        self.assertEqual(snapshot.revisions[0].content, "'''Revision 1''' — café")
        self.assertEqual(snapshot.revisions[0].url, "https://en.wikipedia.org/w/index.php?oldid=10011")
        self.assertEqual(snapshot.revisions[0].valid_to, snapshot.revisions[1].timestamp)
        self.assertEqual(snapshot.revisions[-1].timestamp, datetime(2025, 1, 5))
        self.connection.commit.assert_called_once()

    def test_existing_berlin_and_other_titles_are_not_fetched_or_revalidated(self):
        self.known_pages[1001] = "Vienna"
        reports = self.run_batch("Berlin", "Vienna")
        self.assertEqual([record["status"] for record in reports], [batch.ALREADY_IMPORTED] * 2)
        self.fetch.assert_not_called()
        self.loader.assert_not_called()
        self.cursor.execute.assert_called_once_with("SELECT page_id, title FROM wikipedia_snapshot")
        self.assertEqual(list(self.output.iterdir()), [])

    def test_missing_berlin_and_alias_are_protected_from_latest_import(self):
        self.known_pages.clear()
        self.fetch.return_value = api_response(3354, "Berlin")
        reports = self.run_batch("Berlin", "Berlin alias")
        self.assertEqual([item["status"] for item in reports], ["skipped"] * 2)
        self.fetch.assert_called_once()
        self.loader.assert_not_called()

    def test_distinct_articles_are_fetched_sequentially_with_delay(self):
        self.fetch.side_effect = [api_response(), api_response(1002, "Prague")]
        reports = self.run_batch("Vienna", "Prague")
        self.assertEqual([(item["status"], item["page_id"]) for item in reports],
                         [("inserted", 1001), ("inserted", 1002)])
        self.assertNotEqual(reports[0]["snapshot"], reports[1]["snapshot"])
        self.sleep.assert_called_once_with(batch.REQUEST_DELAY_SECONDS)

    def test_redirect_to_page_already_seen_is_reported_as_existing(self):
        reports = self.run_batch("Vienna", "Vienna alias")
        self.assertEqual([item["status"] for item in reports], ["inserted", batch.ALREADY_IMPORTED])
        self.loader.assert_called_once()

    def test_partial_missing_content_and_duplicate_revisions_fail(self):
        for problem in ("partial", "missing content", "duplicate ID"):
            with self.subTest(problem=problem):
                response = api_response()
                revisions = response["query"]["pages"][0]["revisions"]
                if problem == "partial":
                    revisions.pop()
                elif problem == "missing content":
                    del revisions[0]["slots"]["main"]["content"]
                else:
                    revisions[0]["revid"] = revisions[1]["revid"]
                self.fetch.return_value = response
                report, = self.run_batch("Vienna")
                self.assertEqual(report["status"], "failed")
        self.loader.assert_not_called()
        self.assertEqual(list(self.output.iterdir()), [])

    def test_non_article_namespace_is_skipped_and_missing_namespace_fails(self):
        response = api_response()
        page = response["query"]["pages"][0]
        page["ns"] = 1
        self.fetch.return_value = response
        self.assertEqual(self.run_batch("Talk:Vienna")[0]["status"], "skipped")
        del page["ns"]
        self.assertEqual(self.run_batch("Vienna")[0]["status"], "failed")
        self.loader.assert_not_called()

    def test_parent_chain_latest_id_and_bounds_must_be_supported(self):
        for problem, reason in (("gap", "non-consecutive"), ("latest", "latest revision ID"),
                                ("same second", "Same-second"), ("missing time", "API observation time"),
                                ("non-positive final interval", "coverage end")):
            with self.subTest(problem=problem):
                response = api_response()
                page = response["query"]["pages"][0]
                revisions = page["revisions"]
                if problem == "gap":
                    revisions[0]["parentid"] = 11
                elif problem == "latest":
                    page["lastrevid"] += 1
                elif problem == "same second":
                    revisions[0]["timestamp"] = revisions[1]["timestamp"]
                elif problem == "missing time":
                    del response["curtimestamp"]
                else:
                    response["curtimestamp"] = revisions[0]["timestamp"]
                self.fetch.return_value = response
                report, = self.run_batch("Vienna")
                self.assertEqual(report["status"], "failed")
                self.assertIn(reason, report["reason"])
        self.loader.assert_not_called()

    def test_database_failure_rolls_back_and_the_next_article_can_commit(self):
        self.fetch.side_effect = [api_response(), api_response(1002, "Prague")]
        self.cursor.executemany.side_effect = [batch.pymysql.IntegrityError(1062, "duplicate revision"), 5]
        reports = self.run_batch("Vienna", "Prague")
        self.assertEqual([item["status"] for item in reports], ["failed", "inserted"])
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_called_once()
        self.assertTrue(Path(reports[0]["snapshot"]).is_file())

    def test_repeat_execution_does_not_write(self):
        report, = self.run_batch("Vienna")
        self.known_pages[report["page_id"]] = report["title"]  # The next catalog read sees the commit.
        second, = self.run_batch("Vienna")
        self.assertEqual(second["status"], batch.ALREADY_IMPORTED)
        self.fetch.assert_called_once()
        self.loader.assert_called_once()
        self.cursor.executemany.assert_called_once()

    def test_page_created_since_catalog_read_is_skipped_transactionally(self):
        self.cursor.fetchone.return_value = ("Vienna", datetime(2025, 1, 1), datetime(2025, 1, 10))
        report, = self.run_batch("Vienna")
        self.assertEqual(report["status"], batch.ALREADY_IMPORTED)
        self.cursor.executemany.assert_not_called()
        self.assertFalse(any("INSERT" in call.args[0] for call in self.cursor.execute.call_args_list))

    def test_existing_lookup_finds_a_new_revision_at_its_source_boundary(self):
        self.run_batch("Vienna")
        row = self.cursor.executemany.call_args.args[1][2]
        revision_id, page_id, timestamp, content, url, _, _ = row
        self.cursor.fetchone.return_value = (
            page_id, "Vienna", datetime(2025, 1, 1), datetime(2025, 1, 6, 12),
            revision_id, timestamp, content, url,
        )
        found = find_revision(self.connection, page_id=page_id, title=None, source_at=timestamp)
        self.assertEqual((found["status"], found["revision_id"], found["content"]),
                         ("found", 10013, "'''Revision 3''' — café"))
        self.assertEqual(self.cursor.execute.call_args.args[1], (timestamp,) * 4 + (1001,))


if __name__ == "__main__":
    unittest.main()
