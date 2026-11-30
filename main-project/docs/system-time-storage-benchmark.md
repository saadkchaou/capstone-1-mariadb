# System-time storage benchmark methodology

Milestone 4A measures the storage growth caused by retaining earlier row versions and observes how MariaDB 11.8.10 places current and historical rows in separate partitions. Use the [Windows setup commands](../README.md#milestone-4a--system-time-storage-benchmark). The experiment runs in `capstone_benchmark` with synthetic data.

## Table designs and workload

| Table | Versioning | Partitions |
| --- | --- | --- |
| `storage_ordinary` | Ordinary InnoDB table | None |
| `storage_versioned` | `WITH SYSTEM VERSIONING` | None |
| `storage_partitioned` | `WITH SYSTEM VERSIONING` | `PARTITION BY SYSTEM_TIME (PARTITION p_history HISTORY, PARTITION p_current CURRENT)` |

[The setup SQL](../sql/08_system_time_storage_setup.sql) uses `ROW_FORMAT=DYNAMIC`, ASCII text, `row_id INT UNSIGNED` as the primary key, `bucket SMALLINT UNSIGNED` with a secondary index, `revision_no SMALLINT UNSIGNED`, and `payload VARCHAR(2048)` for each design. MariaDB adds system-time metadata to the versioned designs. Partitioning places that history in `p_history` and the current versions in `p_current`. [MariaDB system-versioned tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/system-versioned-tables)

The default workload inserts 1,000 rows and applies five update rounds. Each row has a bucket computed as `row_id % 16`. The 512-byte ASCII payload starts with a four-digit revision number followed by deterministic SHAKE-256 hex text derived from the row ID. Each round changes the prefix and the `revision_no` column on every row. The remaining bytes and indexed fields stay the same. The runner checks every current row and payload digest against the generated workload across all designs. For a larger comparison, start with `--rows 5000 --rounds 8 --payload-bytes 768`.

The runner measures empty tables, then measures again after inserts and each update round. Every table update commits separately. Python's `perf_counter()` covers execution and commit over the database connection. It excludes the initial `BEGIN`, statistics collection, row verification, and the pause used to separate historical timestamps. The runner rotates the table order by round and repetition to vary which design runs first. Use repeated trials on the same machine and configuration to report variation.

The runner uses `ANALYZE NO_WRITE_TO_BINLOG TABLE` to refresh statistics before each measurement. The regular run needs `CREATE`, `SELECT`, `INSERT`, and `UPDATE` on `capstone_benchmark.*`. `ANALYZE TABLE` uses `SELECT` and `INSERT`. A reset additionally requires `DROP` on the benchmark tables. The runner checks the expected schemas and ownership comments before replacing the three named tables. A failed run can leave successfully committed benchmark rows in place, so inspect the error before deciding whether to rerun with `--reset`. [MariaDB ANALYZE TABLE](https://mariadb.com/docs/server/reference/sql-statements/table-statements/analyze-table)

## Verify in HeidiSQL

1. Open the JSON file printed for the latest completed run that still owns the benchmark tables. Copy `committed_observations[0].utc`. In a HeidiSQL query tab, assign it to `@benchmark_as_of_utc` as a `DATETIME(6)` string by replacing `T` with a space and removing the trailing `Z`. Preserve any fractional seconds.
2. In that same connection, open [08_verify_system_time_storage.sql](../tests/08_verify_system_time_storage.sql) in a query tab and run the whole file with **F9**. Compare the three current-row counts and first-row payload digests. After `r` update rounds on `n` rows, each design has `n` current rows. Each versioned design has `n × r` historical rows and `n × (r + 1)` rows visible through `FOR SYSTEM_TIME ALL`.
3. Both `AS OF` queries should return sample revision `0` and the same digest at the captured instant after the insert commit. In addition, the Python runner verifies all rows at that instant and, when there is more than one update round, at the post-commit instant immediately before the last round. These are real server `NOW(6)` observations in a UTC session. The experiment uses timestamp-based system versioning on committed changes in one writer session. It does not test transaction-ID-based visibility with overlapping transactions.
4. Check `SHOW CREATE TABLE`, `INFORMATION_SCHEMA.PARTITIONS`, and the exact counts for `p_history` and `p_current`. On 11.8.10, a direct `PARTITION (p_history)` selection exposes history rows. The server rejects combining that explicit selector with `FOR SYSTEM_TIME ALL`. The plain `ALL` count spans the whole versioned table. Compare the `partitions` column of the two `EXPLAIN PARTITIONS` results to see whether the tested current-only query was pruned to `p_current`. [MariaDB EXPLAIN](https://mariadb.com/docs/server/reference/sql-statements/administrative-sql-statements/analyze-and-explain-statements/explain)

An explicit reset replaces the live benchmark tables. Earlier JSON files remain independent measurement artifacts and their timestamps apply to those earlier runs.

## Capture results for the report

Keep the JSON produced by each repetition with your report notes. Record the UTC run date, actual MariaDB version, InnoDB page size and relevant settings from `environment`, workload parameters, repetition, and test-machine details. Copy measured values from `measurements` and evidence from `as_of_checks`, `history_samples`, and `partition_plans`. Use this template for each stage and design.

| Repetition | Stage and round | Table | Current rows | History rows | `ALL` rows | Data bytes | Index bytes | Allocated bytes | Update seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| From JSON | Baseline, after insert, or after update | From JSON | From JSON | From JSON | From JSON | From JSON | From JSON | From JSON | From JSON |

Compute allocated growth by subtracting each design's own after-insert allocation from its final allocation. For timings, report the repetitions and their spread, and compare matching rounds and workloads. `null` marks an unavailable measure, such as `FOR SYSTEM_TIME ALL` on the ordinary table or update elapsed time during baseline. `estimated_rows` comes from metadata, while `current_rows`, `system_time_all_rows`, and partition `exact_rows` come from queries.

InnoDB's `DATA_LENGTH` and `INDEX_LENGTH` are page-based allocation estimates. Allocation can grow in steps and includes index and page overhead. The sum omits other database overhead and does not measure physical disk files. An optimizer plan shows partition selection for the tested query. It cannot demonstrate a speedup or compression. The workload uses fixed-size synthetic text and a stable secondary key, so measurements apply to this workload and environment. [MariaDB table storage metadata](https://mariadb.com/docs/server/reference/sql-statements/administrative-sql-statements/show/show-table-status) · [MariaDB partition metadata](https://mariadb.com/docs/server/reference/system-tables/information-schema/information-schema-tables/information-schema-partitions-table)

For the Time Machine, Wikipedia edit timestamps describe source validity. MariaDB system time describes when the local copy changed. This benchmark measures the storage cost of the second timeline. It leaves the project's bitemporal revision schema in place.
