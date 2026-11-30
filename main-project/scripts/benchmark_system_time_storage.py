"""Measure controlled InnoDB storage growth in the dedicated benchmark schema."""

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import platform
import re
import sys
from time import perf_counter, sleep
from uuid import uuid4

import pymysql

from import_wikipedia_revisions import save_snapshot
from load_wikipedia_snapshot import SnapshotError, database_config, format_utc


PROJECT = Path(__file__).resolve().parents[1]
SETUP = PROJECT / "sql" / "08_system_time_storage_setup.sql"
OUTPUT = PROJECT / "data" / "benchmarks"
SCHEMA = "capstone_benchmark"
TABLES = ("storage_ordinary", "storage_versioned", "storage_partitioned")
LOCK = f"{SCHEMA}.system_time_storage"


class BenchmarkError(RuntimeError):
    """A safety precondition or a benchmark verification failed."""


@dataclass(frozen=True)
class Workload:
    rows: int = 1000
    rounds: int = 5
    payload_bytes: int = 512


def qualified(table):
    if table not in TABLES:
        raise BenchmarkError(f"Refusing to access an unrecognized benchmark table: {table}")
    return f"`{SCHEMA}`.`{table}`"


def ownership_marker(table):
    return f"constructor-capstone:4a:{table.removeprefix('storage_')}:v1"


def workload_rows(workload, revision=0):
    prefix = f"{revision:04d}"
    tail_length = workload.payload_bytes - len(prefix)
    for row_id in range(1, workload.rows + 1):
        seed = f"capstone-storage-v1:{row_id}".encode("ascii")
        tail = hashlib.shake_256(seed).hexdigest((tail_length + 1) // 2)[:tail_length]
        yield row_id, row_id % 16, revision, prefix + tail


def digest_rows(rows):
    return [
        {"row_id": row_id, "bucket": bucket, "revision_no": revision, "payload_sha256": hashlib.sha256(payload.encode("ascii")).hexdigest()}
        for row_id, bucket, revision, payload in rows
    ]


def expected_counts(table, current_rows, round_number):
    if table == TABLES[0]:
        return {"current_rows": current_rows, "history_rows": 0, "system_time_all_rows": None}
    return {
        "current_rows": current_rows,
        "history_rows": current_rows * round_number,
        "system_time_all_rows": current_rows * (round_number + 1),
    }


def benchmark_connection_config():
    config = database_config()
    # Connect without selecting the loader's default schema. All benchmark table names are qualified.
    config.pop("database", None)
    return {**config, "cursorclass": pymysql.cursors.DictCursor}


def table_metadata(cursor):
    cursor.execute(
        "SELECT TABLE_NAME AS table_name, TABLE_TYPE AS table_type, ENGINE AS engine, "
        "TABLE_COMMENT AS ownership, ROW_FORMAT AS row_format, TABLE_COLLATION AS table_collation, "
        "TABLE_ROWS AS estimated_rows, DATA_LENGTH AS data_length_bytes, INDEX_LENGTH AS index_length_bytes "
        "FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = %s AND TABLE_NAME IN (%s, %s, %s)",
        (SCHEMA, *TABLES),
    )
    return {row["table_name"]: row for row in cursor.fetchall()}


def partition_metadata(cursor):
    cursor.execute(
        "SELECT PARTITION_NAME AS partition_name, PARTITION_METHOD AS partition_method, "
        "PARTITION_ORDINAL_POSITION AS ordinal_position, PARTITION_DESCRIPTION AS partition_description, "
        "TABLE_ROWS AS estimated_rows, DATA_LENGTH AS data_length_bytes, INDEX_LENGTH AS index_length_bytes, "
        "DATA_FREE AS data_free_bytes FROM INFORMATION_SCHEMA.PARTITIONS "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND PARTITION_NAME IS NOT NULL "
        "ORDER BY PARTITION_ORDINAL_POSITION",
        (SCHEMA, TABLES[2]),
    )
    return list(cursor.fetchall())


def show_create(cursor, table):
    cursor.execute(f"SHOW CREATE TABLE {qualified(table)}")
    return cursor.fetchone()["Create Table"]


def count_rows(cursor, table, *, history=False, partition=None):
    source = qualified(table)
    if partition is not None:
        if table != TABLES[2] or partition not in ("p_history", "p_current") or history:
            raise BenchmarkError("Refusing an unsupported partition count.")
        source += f" PARTITION (`{partition}`)"
    elif history:
        source += " FOR SYSTEM_TIME ALL"
    cursor.execute(f"SELECT COUNT(*) AS row_count FROM {source}")
    return cursor.fetchone()["row_count"]


def owned_tables(cursor, metadata):
    definitions = {}
    for table, row in metadata.items():
        qualified(table)
        expected_type = "BASE TABLE" if table == TABLES[0] else "SYSTEM VERSIONED"
        if (row["ownership"] != ownership_marker(table) or row["engine"] != "InnoDB"
                or row["table_type"] != expected_type or row["row_format"] != "Dynamic"
                or row["table_collation"] != "ascii_bin"):
            raise BenchmarkError(f"Refusing to use {SCHEMA}.{table}: unexpected benchmark table metadata.")
        ddl = show_create(cursor, table)
        # Ignore formatting and integer display widths in MariaDB's normalized DDL.
        compact = " ".join(ddl.lower().replace("`", "").split())
        compact = re.sub(r"\b(int|smallint)\(\d+\)", r"\1", compact)
        shape = re.match(r"create table \w+ \((.+?)\) engine\s*=", compact)
        expected_shape = (
            "row_id int unsigned not null, bucket smallint unsigned not null, revision_no smallint unsigned not null, "
            "payload varchar(2048) not null, primary key (row_id), key by_bucket (bucket)"
        )
        roles = re.findall(r"\bpartition (\w+) (history|current)\b", compact)
        partitioned = table == TABLES[2]
        if (shape is None or shape[1].strip() != expected_shape
                or ("partition by" in compact) != partitioned
                or (partitioned and "partition by system_time (" not in compact)
                or roles != ([("p_history", "history"), ("p_current", "current")] if partitioned else [])):
            raise BenchmarkError(f"Refusing to use {SCHEMA}.{table}: unexpected benchmark table definition.")
        definitions[table] = ddl
    return definitions


def prepare_tables(cursor, reset):
    metadata = table_metadata(cursor)
    existing = owned_tables(cursor, metadata)  # Check all candidates before dropping any table.
    if reset:
        for table in existing:
            cursor.execute(f"DROP TABLE {qualified(table)}")
    else:
        for table in existing:
            if count_rows(cursor, table, history=table != TABLES[0]):
                raise BenchmarkError(f"{SCHEMA}.{table} already contains rows. Use --reset to replace the benchmark tables.")

    # This static file contains CREATE statements only. The CLI accepts no schema or table names.
    for statement in SETUP.read_text(encoding="utf-8").split(";"):
        if statement.strip():
            cursor.execute(statement)
    definitions = owned_tables(cursor, table_metadata(cursor))
    if definitions.keys() != set(TABLES):
        raise BenchmarkError("The three benchmark tables are not all available.")
    return definitions


def environment_settings(cursor):
    cursor.execute(
        "SELECT VERSION() AS mariadb_version, @@SESSION.time_zone AS session_time_zone, "
        "@@SESSION.tx_isolation AS transaction_isolation, @@SESSION.autocommit AS autocommit, "
        "@@SESSION.system_versioning_asof AS system_versioning_asof, @@SESSION.sql_mode AS sql_mode, "
        "@@GLOBAL.secure_timestamp AS secure_timestamp, @@GLOBAL.innodb_page_size AS innodb_page_size_bytes, "
        "@@GLOBAL.innodb_file_per_table AS innodb_file_per_table, "
        "@@GLOBAL.innodb_stats_persistent AS innodb_stats_persistent, "
        "@@GLOBAL.innodb_stats_auto_recalc AS innodb_stats_auto_recalc, "
        "@@GLOBAL.innodb_flush_log_at_trx_commit AS innodb_flush_log_at_trx_commit, "
        "@@GLOBAL.log_bin AS log_bin, @@GLOBAL.sync_binlog AS sync_binlog"
    )
    settings = cursor.fetchone()
    if "MariaDB" not in settings["mariadb_version"]:
        raise BenchmarkError("This experiment requires MariaDB system versioning.")
    if settings["session_time_zone"] != "+00:00" or settings["system_versioning_asof"] != "DEFAULT":
        raise BenchmarkError("The benchmark requires a UTC session with the default system-time view.")
    return {**settings, "python_version": platform.python_version(), "client_platform": platform.system()}


def storage_bytes(metadata):
    data_bytes, index_bytes = metadata["data_length_bytes"], metadata["index_length_bytes"]
    return {
        "data_length_bytes": data_bytes,
        "index_length_bytes": index_bytes,
        "allocated_total_bytes": data_bytes + index_bytes if data_bytes is not None and index_bytes is not None else None,
    }


def select_digests(cursor, table, *, instant=None):
    source = qualified(table)
    params = None
    if instant is not None:
        source += " FOR SYSTEM_TIME AS OF TIMESTAMP %s"
        params = (instant,)
    cursor.execute(
        f"SELECT row_id, bucket, revision_no, SHA2(payload, 256) AS payload_sha256 FROM {source} ORDER BY row_id", params
    )
    return list(cursor.fetchall())


def measure(cursor, stage, revision, expected, update_times):
    table_list = ", ".join(map(qualified, TABLES))
    cursor.execute(f"ANALYZE NO_WRITE_TO_BINLOG TABLE {table_list}")
    analyze = list(cursor.fetchall())
    for result in analyze:
        if result["Msg_type"].lower() == "error":
            raise BenchmarkError(f"ANALYZE TABLE failed for {result['Table']}: {result['Msg_text']}")
    metadata = table_metadata(cursor)
    if metadata.keys() != set(TABLES):
        raise BenchmarkError("The benchmark tables changed during the run.")
    designs = []
    for table in TABLES:
        current = select_digests(cursor, table)
        if current != expected:
            raise BenchmarkError(f"Current row contents differ from the workload in {table} at {stage}.")
        all_rows = count_rows(cursor, table, history=True) if table != TABLES[0] else None
        counts = {"current_rows": len(current), "system_time_all_rows": all_rows,
                  "history_rows": all_rows - len(current) if all_rows is not None else 0}
        if counts != expected_counts(table, len(expected), revision):
            raise BenchmarkError(f"Unexpected version counts for {table} at {stage}: {counts}")
        designs.append({
            "table": table, **counts, **storage_bytes(metadata[table]),
            "estimated_rows": metadata[table]["estimated_rows"], "update_elapsed_seconds": update_times.get(table),
        })

    partitions = partition_metadata(cursor)
    if [(row["partition_name"], row["partition_method"]) for row in partitions] != [
        ("p_history", "SYSTEM_TIME"), ("p_current", "SYSTEM_TIME")
    ]:
        raise BenchmarkError("Expected separate SYSTEM_TIME history and current partitions.")
    intended_counts = {"p_history": len(expected) * revision, "p_current": len(expected)}
    for row in partitions:
        name = row["partition_name"]
        row["exact_rows"] = count_rows(cursor, TABLES[2], partition=name)
        if row["exact_rows"] != intended_counts[name]:
            raise BenchmarkError(f"Unexpected physical partition count in {name} at {stage}.")
        row.update(storage_bytes(row))
    return {
        "stage": stage, "completed_update_rounds": revision, "update_order": list(update_times),
        "tables": designs, "partitions": partitions, "analyze_messages": analyze,
    }


def server_now(cursor):
    cursor.execute("SELECT NOW(6) AS instant")
    return cursor.fetchone()["instant"]


def verify_history(cursor, workload, points):
    checks = []
    for revision, instant in points:
        expected = digest_rows(workload_rows(workload, revision))
        for table in TABLES[1:]:
            actual = select_digests(cursor, table, instant=instant)
            if actual != expected:
                raise BenchmarkError(f"{table} returned incorrect historical content at {format_utc(instant)}.")
            checks.append({"table": table, "as_of_utc": format_utc(instant), "expected_revision_no": revision,
                           "matched_rows": len(actual), "first_row": actual[0]})

    expected_sample = [
        (revision, digest_rows([next(workload_rows(workload, revision))])[0]["payload_sha256"])
        for revision in range(workload.rounds + 1)
    ]
    samples = {}
    for table in TABLES[1:]:
        cursor.execute(
            f"SELECT revision_no, SHA2(payload, 256) AS payload_sha256, ROW_START AS row_start, ROW_END AS row_end "
            f"FROM {qualified(table)} FOR SYSTEM_TIME ALL WHERE row_id = 1 ORDER BY ROW_START"
        )
        samples[table] = [
            {"revision_no": row["revision_no"], "payload_sha256": row["payload_sha256"],
             "row_start_utc": format_utc(row["row_start"]), "row_end_utc": format_utc(row["row_end"])}
            for row in cursor.fetchall()
        ]
        if [(row["revision_no"], row["payload_sha256"]) for row in samples[table]] != expected_sample:
            raise BenchmarkError(f"Incorrect history for the first row in {table}.")
    return checks, samples


def explain_partitions(cursor):
    source = qualified(TABLES[2])
    plans = {}
    for label, clause in (("current_only", ""), ("with_history", " FOR SYSTEM_TIME ALL")):
        cursor.execute(f"EXPLAIN PARTITIONS SELECT row_id, payload FROM {source}{clause} WHERE bucket = %s", (1,))
        plans[label] = list(cursor.fetchall())
    return plans


def run_benchmark(connection, workload, *, reset, repetition, repetitions):
    started_at = utc_now()
    with connection.cursor() as cursor:
        settings = environment_settings(cursor)
        definitions = prepare_tables(cursor, reset)
        print(f"Run {repetition}/{repetitions}: baseline", flush=True)
        measurements = [measure(cursor, "baseline", 0, [], {})]

        initial = list(workload_rows(workload))
        connection.begin()
        for table in TABLES:
            cursor.executemany(
                f"INSERT INTO {qualified(table)} (row_id, bucket, revision_no, payload) VALUES (%s, %s, %s, %s)", initial
            )
        connection.commit()
        observations = [(0, server_now(cursor))]
        sleep(0.01)  # Separate the captured post-commit time from the first UPDATE outside the timing window.
        print(f"Run {repetition}/{repetitions}: initial inserts", flush=True)
        measurements.append(measure(cursor, "after_insert", 0, digest_rows(initial), {}))

        for revision in range(1, workload.rounds + 1):
            print(f"Run {repetition}/{repetitions}: update round {revision}/{workload.rounds}", flush=True)
            timings = {}
            offset = (revision + repetition - 2) % len(TABLES)
            for table in TABLES[offset:] + TABLES[:offset]:
                connection.begin()
                started = perf_counter()
                changed = cursor.execute(
                    f"UPDATE {qualified(table)} SET revision_no = %s, payload = CONCAT(%s, SUBSTRING(payload, 5)) "
                    "WHERE row_id BETWEEN 1 AND %s", (revision, f"{revision:04d}", workload.rows)
                )
                if changed != workload.rows:
                    raise BenchmarkError(f"{table} changed {changed} rows. Expected {workload.rows}.")
                connection.commit()
                timings[table] = perf_counter() - started
            observations.append((revision, server_now(cursor)))
            expected = digest_rows(workload_rows(workload, revision))
            measurements.append(measure(cursor, "after_update", revision, expected, timings))

        points = [observations[0]]
        if workload.rounds > 1:
            points.append(observations[-2])
        as_of_checks, samples = verify_history(cursor, workload, points)
        plans = explain_partitions(cursor)
        return {
            "schema_version": 1, "benchmark": "system_time_storage", "database": SCHEMA,
            "started_at_utc": started_at, "completed_at_utc": utc_now(),
            "configuration": {**asdict(workload), "repetition": repetition, "repetitions": repetitions, "reset": reset},
            "environment": settings, "show_create_table": definitions, "measurements": measurements,
            "committed_observations": [{"revision_no": revision, "utc": format_utc(instant)} for revision, instant in observations],
            "as_of_checks": as_of_checks, "history_samples": samples, "partition_plans": plans,
        }


def utc_now():
    return format_utc(datetime.now(timezone.utc).replace(tzinfo=None))


def save_result(result, output=OUTPUT):
    stamp = result["started_at_utc"].replace("-", "").replace(":", "")
    path = output / f"system-time-storage-{stamp}-{uuid4().hex}.json"
    save_snapshot(result, path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=1000, help="Initial rows per table (1–10000)")
    parser.add_argument("--rounds", type=int, default=5, help="Update rounds (1–10)")
    parser.add_argument("--payload-bytes", type=int, default=512, help="Fixed ASCII bytes per payload (32–2048)")
    parser.add_argument("--repetitions", type=int, default=1, help="Independent runs (1–5, requires --reset for repeats)")
    parser.add_argument("--reset", action="store_true", help="Drop and recreate the three owned benchmark tables only")
    args = parser.parse_args()
    if not 1 <= args.rows <= 10000 or not 1 <= args.rounds <= 10 or not 32 <= args.payload_bytes <= 2048:
        parser.error("Use 1–10000 rows, 1–10 rounds and 32–2048 payload bytes.")
    if not 1 <= args.repetitions <= 5 or (args.repetitions > 1 and not args.reset):
        parser.error("Use 1–5 repetitions. More than one requires explicit --reset.")

    workload = Workload(args.rows, args.rounds, args.payload_bytes)
    try:
        with pymysql.connect(**benchmark_connection_config()) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT GET_LOCK(%s, 0) AS acquired", (LOCK,))
                if cursor.fetchone()["acquired"] != 1:
                    raise BenchmarkError("Another runner holds the capstone_benchmark advisory lock.")
            try:
                for repetition in range(1, args.repetitions + 1):
                    result = run_benchmark(connection, workload, reset=args.reset,
                                           repetition=repetition, repetitions=args.repetitions)
                    print(f"Saved {save_result(result)}", flush=True)
            except (BenchmarkError, pymysql.MySQLError, OSError):
                if connection.open:
                    connection.rollback()
                raise
    except (BenchmarkError, SnapshotError, pymysql.MySQLError, OSError) as error:
        print(f"Benchmark failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
