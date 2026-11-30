from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_system_time_storage as benchmark


def sample_metadata(table):
    return {
        "table_name": table, "ownership": benchmark.ownership_marker(table), "engine": "InnoDB",
        "table_type": "BASE TABLE" if table == benchmark.TABLES[0] else "SYSTEM VERSIONED",
        "row_format": "Dynamic", "table_collation": "ascii_bin", "estimated_rows": 8,
        "data_length_bytes": 65536, "index_length_bytes": 16384,
    }


class WorkloadTests(unittest.TestCase):
    def test_payload_is_reproducible_and_constant_size(self):
        config = benchmark.Workload(rows=4, rounds=2, payload_bytes=33)
        initial = list(benchmark.workload_rows(config))
        updated = list(benchmark.workload_rows(config, 2))
        self.assertEqual(initial, list(benchmark.workload_rows(config)))
        self.assertEqual(len({row[3] for row in initial}), config.rows)
        for original, changed in zip(initial, updated, strict=True):
            self.assertEqual(changed[:3], (original[0], original[1], 2))
            self.assertEqual(changed[3], "0002" + original[3][4:])
            self.assertEqual(len(changed[3].encode("ascii")), 33)
            self.assertNotEqual(original[3], changed[3])

    def test_expected_row_version_counts_include_baseline_and_inserts(self):
        ordinary, versioned, partitioned = benchmark.TABLES
        for table in (versioned, partitioned):
            self.assertEqual(benchmark.expected_counts(table, 0, 0)["system_time_all_rows"], 0)
            self.assertEqual(benchmark.expected_counts(table, 10, 0)["system_time_all_rows"], 10)
            self.assertEqual(benchmark.expected_counts(table, 10, 3),
                             {"current_rows": 10, "history_rows": 30, "system_time_all_rows": 40})
        self.assertEqual(benchmark.expected_counts(ordinary, 10, 3),
                         {"current_rows": 10, "history_rows": 0, "system_time_all_rows": None})

    def test_measurement_checks_identical_contents_and_separates_estimates(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [{"Msg_type": "status", "Msg_text": "OK"}]
        expected = benchmark.digest_rows(benchmark.workload_rows(benchmark.Workload(rows=2), 1))
        partitions = [
            {"partition_name": name, "partition_method": "SYSTEM_TIME", "estimated_rows": 7,
             "data_length_bytes": 16384, "index_length_bytes": 16384}
            for name in ("p_history", "p_current")
        ]
        with (patch.object(benchmark, "select_digests", return_value=expected) as select,
              patch.object(benchmark, "count_rows", side_effect=[4, 4, 2, 2]),
              patch.object(benchmark, "table_metadata", return_value={t: sample_metadata(t) for t in benchmark.TABLES}),
              patch.object(benchmark, "partition_metadata", return_value=partitions)):
            times = {table: 0.125 for table in benchmark.TABLES}
            result = benchmark.measure(cursor, "after_update", 1, expected, times)
            self.assertEqual([call.args[1] for call in select.call_args_list], list(benchmark.TABLES))
        self.assertEqual(result["update_order"], list(benchmark.TABLES))
        self.assertEqual([table["allocated_total_bytes"] for table in result["tables"]], [81920] * 3)
        self.assertEqual([table["update_elapsed_seconds"] for table in result["tables"]], [0.125] * 3)
        self.assertEqual([(row["estimated_rows"], row["exact_rows"]) for row in result["partitions"]], [(7, 2)] * 2)

    def test_measurement_rejects_content_drift(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = []
        expected = benchmark.digest_rows(benchmark.workload_rows(benchmark.Workload(rows=1)))
        with (patch.object(benchmark, "select_digests", return_value=[]),
              patch.object(benchmark, "table_metadata", return_value={t: sample_metadata(t) for t in benchmark.TABLES}),
              self.assertRaisesRegex(benchmark.BenchmarkError, "Current row contents differ")):
            benchmark.measure(cursor, "after_insert", 0, expected, {})

    def test_result_contract_records_configuration_and_changes_every_table(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.execute.return_value = 2
        times = [datetime(2025, 1, 1, 12, minute) for minute in range(3)]
        with (patch.object(benchmark, "environment_settings", return_value={"mariadb_version": "mocked"}),
              patch.object(benchmark, "prepare_tables", return_value={}),
              patch.object(benchmark, "measure", side_effect=lambda cursor, stage, number, expected, timings: {"stage": stage}),
              patch.object(benchmark, "server_now", side_effect=times),
              patch.object(benchmark, "verify_history", return_value=([], {})) as verify,
              patch.object(benchmark, "explain_partitions", return_value={}), redirect_stdout(StringIO())):
            result = benchmark.run_benchmark(connection, benchmark.Workload(2, 2, 32), reset=True,
                                             repetition=1, repetitions=2)
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["database"], "capstone_benchmark")
        self.assertEqual(result["configuration"], {"rows": 2, "rounds": 2, "payload_bytes": 32,
                                                    "repetition": 1, "repetitions": 2, "reset": True})
        self.assertEqual([phase["stage"] for phase in result["measurements"]],
                         ["baseline", "after_insert", "after_update", "after_update"])
        self.assertEqual([item["utc"] for item in result["committed_observations"]],
                         ["2025-01-01T12:00:00Z", "2025-01-01T12:01:00Z", "2025-01-01T12:02:00Z"])
        self.assertTrue(result["started_at_utc"].endswith("Z"))
        self.assertTrue(result["completed_at_utc"].endswith("Z"))
        self.assertEqual(verify.call_args.args[2], [(0, times[0]), (1, times[1])])
        self.assertEqual([call.args[1] for call in cursor.executemany.call_args_list],
                         [list(benchmark.workload_rows(benchmark.Workload(2, 2, 32)))] * 3)
        self.assertEqual([call.args[1] for call in cursor.execute.call_args_list],
                         [(1, "0001", 2)] * 3 + [(2, "0002", 2)] * 3)
        self.assertEqual(connection.commit.call_count, 7)


class SafetyTests(unittest.TestCase):
    def test_connections_and_statements_are_isolated(self):
        with patch.object(benchmark, "database_config", return_value={"database": "capstone_main", "host": "localhost"}):
            config = benchmark.benchmark_connection_config()
        self.assertNotIn("database", config)
        for table in benchmark.TABLES:
            self.assertEqual(benchmark.qualified(table), f"`capstone_benchmark`.`{table}`")
        for table in ("wikipedia_revision", "capstone_main.storage_ordinary", "unrelated"):
            with self.subTest(table=table), self.assertRaisesRegex(benchmark.BenchmarkError, "Refusing"):
                benchmark.qualified(table)

    def test_reset_refuses_owned_name_with_unrelated_data_before_any_drop(self):
        cursor = MagicMock()
        ordinary, versioned, _ = benchmark.TABLES
        wrong = {**sample_metadata(versioned), "ownership": "user data"}
        ddl = ("CREATE TABLE storage_ordinary (row_id int unsigned not null, bucket smallint unsigned not null, "
               "revision_no smallint unsigned not null, payload varchar(2048) not null, "
               "PRIMARY KEY (row_id), KEY by_bucket (bucket)) ENGINE=InnoDB")
        with (patch.object(benchmark, "table_metadata", return_value={ordinary: sample_metadata(ordinary), versioned: wrong}),
              patch.object(benchmark, "show_create", return_value=ddl),
              self.assertRaisesRegex(benchmark.BenchmarkError, "unexpected benchmark table metadata")):
            benchmark.prepare_tables(cursor, reset=True)
        cursor.execute.assert_not_called()

    def test_owned_marker_does_not_allow_an_altered_table_to_be_reset(self):
        cursor = MagicMock()
        table = benchmark.TABLES[0]
        ddl = ("CREATE TABLE storage_ordinary (row_id int unsigned not null, bucket smallint unsigned not null, "
               "revision_no smallint unsigned not null, payload varchar(2048) not null, custom_data int, "
               "PRIMARY KEY (row_id), KEY by_bucket (bucket)) ENGINE=InnoDB")
        with (patch.object(benchmark, "table_metadata", return_value={table: sample_metadata(table)}),
              patch.object(benchmark, "show_create", return_value=ddl),
              self.assertRaisesRegex(benchmark.BenchmarkError, "unexpected benchmark table definition")):
            benchmark.prepare_tables(cursor, reset=True)
        cursor.execute.assert_not_called()

    def test_reset_never_accepts_an_unrelated_table_name(self):
        cursor = MagicMock()
        with (patch.object(benchmark, "table_metadata", return_value={"storage_ordinary_archive": {}}),
              self.assertRaisesRegex(benchmark.BenchmarkError, "unrecognized benchmark table")):
            benchmark.prepare_tables(cursor, reset=True)
        cursor.execute.assert_not_called()

    def test_rerun_with_history_requires_explicit_reset(self):
        cursor = MagicMock()
        versioned = benchmark.TABLES[1]
        with (patch.object(benchmark, "table_metadata", return_value={versioned: sample_metadata(versioned)}),
              patch.object(benchmark, "owned_tables", return_value={versioned: "SHOW CREATE"}),
              patch.object(benchmark, "count_rows", return_value=2) as count,
              self.assertRaisesRegex(benchmark.BenchmarkError, "already contains rows")):
            benchmark.prepare_tables(cursor, reset=False)
        count.assert_called_once_with(cursor, versioned, history=True)
        cursor.execute.assert_not_called()

    def test_timed_repeat_requires_reset_flag(self):
        with (patch.object(sys, "argv", ["benchmark", "--repetitions", "2"]),
              patch.object(benchmark.pymysql, "connect") as connect, redirect_stderr(StringIO()),
              self.assertRaises(SystemExit) as raised):
            benchmark.main()
        self.assertEqual(raised.exception.code, 2)
        connect.assert_not_called()

    def test_reports_mariadb_failure_without_saving_a_result(self):
        stderr = StringIO()
        with (patch.object(sys, "argv", ["benchmark"]), patch.object(benchmark, "benchmark_connection_config", return_value={}),
              patch.object(benchmark.pymysql, "connect", side_effect=benchmark.pymysql.OperationalError(2003, "database offline")),
              patch.object(benchmark, "save_result") as save, redirect_stderr(stderr)):
            self.assertEqual(benchmark.main(), 1)
        save.assert_not_called()
        self.assertIn("database offline", stderr.getvalue())

    def test_each_result_uses_a_fresh_file_even_with_same_timestamp(self):
        result = {"schema_version": 1, "started_at_utc": "2025-01-01T00:00:00Z", "measurements": []}
        with TemporaryDirectory() as directory:
            first = benchmark.save_result(result, Path(directory))
            second = benchmark.save_result(result, Path(directory))
            self.assertNotEqual(first, second)
            self.assertEqual(json.loads(first.read_text(encoding="utf-8")), result)
            self.assertEqual(json.loads(second.read_text(encoding="utf-8")), result)


if __name__ == "__main__":
    unittest.main()
