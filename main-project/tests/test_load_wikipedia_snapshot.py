from datetime import datetime
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import load_wikipedia_snapshot as loader


def example_snapshot():
    """Synthetic JSON in the same shape and order as the latest-revisions importer."""
    return {
        "schema_version": 1,
        "page_id": 900010,
        "title": "Example",
        "retrieved_at_utc": "2025-01-06T00:00:00Z",
        "source_url": loader.source_url("Example", ()),
        "revisions": [
            {
                "revision_id": 910010 + day,
                "revision_timestamp_utc": f"2025-01-0{day}T00:00:00Z",
                "content": f"'''Synthetic {day}'''\nCafé · 東京 · 🌍",
                "revision_url": f"{loader.WIKI}/w/index.php?oldid={910010 + day}",
            }
            for day in range(5, 0, -1)
        ],
    }


class SnapshotParsingTests(unittest.TestCase):
    def test_utf8_json_and_original_timestamps(self):
        payload = json.dumps(example_snapshot(), ensure_ascii=False).encode("utf-8")
        snapshot = loader.parse_snapshot(json.loads(payload))
        self.assertEqual(snapshot.page_id, 900010)
        self.assertEqual(snapshot.title, "Example")
        self.assertEqual([item.revision_id for item in snapshot.revisions], list(range(910011, 910016)))
        for day, revision in enumerate(snapshot.revisions, 1):
            self.assertEqual(revision.timestamp, datetime(2025, 1, day))
            self.assertEqual(revision.valid_to, datetime(2025, 1, day + 1))
            self.assertEqual(revision.content, f"'''Synthetic {day}'''\nCafé · 東京 · 🌍")

    def test_missing_and_invalid_snapshot_fields(self):
        for field, value in (("schema_version", True), ("page_id", 0), ("page_id", 2**64),
                             ("title", None), ("retrieved_at_utc", "2025-02-30T00:00:00Z"),
                             ("source_url", "https://elsewhere.example/api")):
            with self.subTest(field=field, value=value):
                body = example_snapshot()
                body[field] = value
                with self.assertRaises(loader.SnapshotError):
                    loader.parse_snapshot(body)
        body = example_snapshot()
        del body["revisions"]
        with self.assertRaisesRegex(loader.SnapshotError, "complete five-revision"):
            loader.parse_snapshot(body)

    def test_partial_batch(self):
        body = example_snapshot()
        body["revisions"].pop()
        with self.assertRaisesRegex(loader.SnapshotError, "Partial imports"):
            loader.parse_snapshot(body)

    def test_missing_content_and_invalid_revision_fields(self):
        for field in ("revision_id", "revision_timestamp_utc", "content", "revision_url"):
            with self.subTest(field=field):
                body = example_snapshot()
                del body["revisions"][0][field]
                with self.assertRaises(loader.SnapshotError):
                    loader.parse_snapshot(body)

    def test_duplicate_ids_and_same_second_revisions(self):
        body = example_snapshot()
        body["revisions"][1] = dict(body["revisions"][0])
        with self.assertRaisesRegex(loader.SnapshotError, "Duplicate revision ID"):
            loader.parse_snapshot(body)
        body = example_snapshot()
        body["revisions"][0]["revision_timestamp_utc"] = body["revisions"][1]["revision_timestamp_utc"]
        with self.assertRaisesRegex(loader.SnapshotError, "Same-second"):
            loader.parse_snapshot(body)

    def test_bad_coverage_end(self):
        body = example_snapshot()
        body["retrieved_at_utc"] = body["revisions"][0]["revision_timestamp_utc"]
        with self.assertRaisesRegex(loader.SnapshotError, "coverage end must be later"):
            loader.parse_snapshot(body)

    def test_rejects_unverified_pinned_batch(self):
        body = example_snapshot()
        ids = [item["revision_id"] for item in body["revisions"]]
        body["source_url"] = loader.source_url("", ids)
        with self.assertRaisesRegex(loader.SnapshotError, "verified consecutive Berlin"):
            loader.parse_snapshot(body)

    def test_original_berlin_replay_cannot_extend_coverage(self):
        ids = loader.ORIGINAL_BERLIN_TIMESTAMPS
        body = {
            "schema_version": 1,
            "page_id": 3354,
            "title": "Berlin",
            "retrieved_at_utc": "2027-01-01T00:00:00Z",
            "source_url": loader.source_url("", ids),
            "revisions": [
                {"revision_id": rid, "revision_timestamp_utc": timestamp,
                 "content": "Synthetic placeholder", "revision_url": f"{loader.WIKI}/w/index.php?oldid={rid}"}
                for rid, timestamp in ids.items()
            ],
        }
        snapshot = loader.parse_snapshot(body)
        self.assertEqual(snapshot.retrieved_at, datetime(2027, 1, 1))
        self.assertEqual(snapshot.revisions[-1].valid_to, datetime(2026, 11, 29, 16, 42, 30))

    def test_query_timestamp_accepts_microseconds_and_requires_utc(self):
        self.assertEqual(loader.utc_datetime("2025-01-01T23:59:59.999999Z", "--at", fractional=True),
                         datetime(2025, 1, 1, 23, 59, 59, 999999))
        with self.assertRaises(loader.SnapshotError):
            loader.utc_datetime("2025-01-01T00:00:00+01:00", "--at", fractional=True)


class DatabaseOperationTests(unittest.TestCase):
    def setUp(self):
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.snapshot = loader.parse_snapshot(example_snapshot())

    def test_first_import_inserts_all_five_and_commits(self):
        self.cursor.fetchone.return_value = None
        counts = loader.load_snapshot(self.connection, self.snapshot)
        self.assertEqual(counts, {"inserted": 5, "unchanged": 0, "rejected": 0})
        self.assertEqual(self.cursor.executemany.call_args.args[1], loader.revision_rows(self.snapshot))
        self.connection.begin.assert_called_once()
        self.connection.commit.assert_called_once()
        self.connection.rollback.assert_not_called()

    def test_reimport_only_reads(self):
        self.cursor.fetchone.return_value = ("Example", datetime(2025, 1, 1), datetime(2025, 1, 6))
        self.cursor.fetchall.return_value = tuple(loader.revision_rows(self.snapshot))
        counts = loader.load_snapshot(self.connection, self.snapshot)
        self.assertEqual(counts, {"inserted": 0, "unchanged": 5, "rejected": 0})
        self.assertTrue(all(call.args[0].startswith("SELECT") for call in self.cursor.execute.call_args_list))
        self.cursor.executemany.assert_not_called()
        self.connection.commit.assert_called_once()

    def test_incompatible_existing_snapshot_rolls_back(self):
        self.cursor.fetchone.return_value = ("Example", datetime(2025, 1, 1), datetime(2025, 1, 6))
        self.cursor.fetchall.return_value = tuple(loader.revision_rows(self.snapshot)[:-1])
        with self.assertRaisesRegex(loader.SnapshotError, "different snapshot"):
            loader.load_snapshot(self.connection, self.snapshot)
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_failed_revision_write_rolls_back_snapshot(self):
        self.cursor.fetchone.return_value = None
        self.cursor.executemany.side_effect = RuntimeError("Simulated revision write failure")
        with self.assertRaisesRegex(RuntimeError, "Simulated revision write failure"):
            loader.load_snapshot(self.connection, self.snapshot)
        self.assertTrue(self.cursor.execute.call_args.args[0].startswith("INSERT INTO wikipedia_snapshot"))
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_query_reports_boundary_result_with_original_content_and_url(self):
        revision = self.snapshot.revisions[1]
        args = (900010, "Example", datetime(2025, 1, 1), datetime(2025, 1, 6))
        self.cursor.fetchone.return_value = (*args, revision.revision_id, revision.timestamp, revision.content, revision.url)
        result = loader.find_revision(self.connection, page_id=None, title="Example", source_at=revision.timestamp)
        self.assertEqual((result["status"], result["revision_id"]), ("found", 910012))
        self.assertEqual(result["content"], revision.content)
        self.assertEqual(result["revision_timestamp_utc"], "2025-01-02T00:00:00Z")
        self.assertEqual(result["revision_url"], revision.url)
        self.assertEqual(self.cursor.execute.call_args.args[1], (revision.timestamp,) * 4 + ("Example",))

    def test_absent_coverage_has_explicit_status(self):
        self.cursor.fetchone.return_value = (900010, "Example", datetime(2025, 1, 1), datetime(2025, 1, 6),
                                             None, None, None, None)
        result = loader.find_revision(self.connection, page_id=900010, title=None, source_at=datetime(2025, 1, 7))
        self.assertEqual(result["status"], "outside known coverage")
        self.assertEqual(result["coverage_end_utc"], "2025-01-06T00:00:00Z")
        self.cursor.fetchone.return_value = None
        result = loader.find_revision(self.connection, page_id=900011, title=None, source_at=datetime(2025, 1, 7))
        self.assertEqual(result["reason"], "page has no imported snapshot")


if __name__ == "__main__":
    unittest.main()
