# Time models for Wikipedia revision history

A historical-date query asks which Wikipedia revision was in effect at a given UTC instant. The Wikipedia Time Machine implements **Experiment B**, the bitemporal model, on **MariaDB 11.8.10**. The three experiments below use synthetic revision IDs, dates, and text to compare the alternatives.

## Implemented model and selection rationale

The [implemented schema](../sql/05_wikipedia_snapshot_schema.sql) stores the API request, retrieval timestamp, and known source coverage in `wikipedia_snapshot`. Each row in `wikipedia_revision` has an original Wikipedia UTC edit timestamp and a half-open application-time interval declared by `PERIOD FOR wikipedia_time (valid_from_utc, valid_to_utc)`. The unique key on `(page_id, wikipedia_time WITHOUT OVERLAPS)` prevents overlapping active source intervals for a page. `WITH SYSTEM VERSIONING` preserves local row versions as the database changes. [MariaDB application-time periods](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/application-time-periods) · [MariaDB bitemporal tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/bitemporal-tables)

The [implemented source lookup](../sql/06_query_wikipedia_history.sql) filters for the page and its known coverage, then uses `valid_from_utc <= t AND t < valid_to_utc`, where `t` is the requested Wikipedia time. `FOR SYSTEM_TIME AS OF` takes a separate local MariaDB instant and reconstructs the database view at that time. `FOR SYSTEM_TIME ALL` exposes the locally retained row versions. An older Wikipedia edit can therefore have a source date years before its first local system version. [MariaDB system-versioned tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/system-versioned-tables)

Experiment A preserves a local audit trail, but its system period records import-time writes. A source-date lookup would still require deriving validity from the retained edits, and the demo has no source non-overlap constraint. Experiment C can encode source validity into system periods, but this repurposes the local system clock and requires permission to insert explicit system history. The experiment also accepted overlapping system intervals and repeated revision IDs with different period ends. Experiment B keeps the two clocks meaningful, enforces source non-overlap in MariaDB, and uses ordinary writes to populate local system history.

## Comparison of the experiments

Run the query examples after the corresponding demo in the same connection, with `capstone_main` selected and the session time zone set to `'+00:00'`.

| Option | What the clock represents | How it uses `FOR SYSTEM_TIME` |
| --- | --- | --- |
| A. Import-time system versioning | Local database writes. The source revision timestamp is a regular column. | `AS OF` retrieves an earlier local state. An independent source-time query would have to examine the source dates of retained revisions, for example with `ALL`. |
| B. Bitemporal periods (implemented) | Source validity in an application period and local database history in the system period. | A predicate on the application period handles the Wikipedia date. A separate `AS OF` clause can choose an earlier local view. |
| C. Explicit historical system periods | Source validity loaded into MariaDB's system period. | `AS OF` takes the Wikipedia date directly within the tested coverage, if the server allows loading explicit history. |

## A. Import-time system versioning

The [A schema](../sql/02_import_time_demo.sql) keeps one current row per `article_id`, with `revision_id`, `source_revision_utc` (`DATETIME(6)`), and `content`. `WITH SYSTEM VERSIONING` captures the previous records automatically. `ALL` shows the three synthetic versions with local write timestamps, and using the 2021 source date as `AS OF` gives zero rows. An `AS OF` query at the saved local instant after the first write returns the first revision. [MariaDB system-versioned tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/system-versioned-tables)

```sql
SELECT revision_id, source_revision_utc, content, ROW_START, ROW_END
FROM temporal_import_time_demo FOR SYSTEM_TIME ALL
WHERE article_id = 900001
ORDER BY ROW_START;

SELECT revision_id, content
FROM temporal_import_time_demo FOR SYSTEM_TIME AS OF TIMESTAMP @a_after_first_write
WHERE article_id = 900001;
```

This uses ordinary inserts and updates and provides a local audit trail. Answering a source-date question would require searching the retained source timestamps at or before the target instant, plus coverage and tie handling. The demo's system versioning provides local change history and has no constraint enforcing source continuity or deduplication.

## B. Application-time and bitemporal periods

The [B schema](../sql/03_bitemporal_demo.sql) stores `article_id`, `revision_id` as the primary key, `content`, and two UTC `DATETIME(6)` boundaries. It declares `PERIOD FOR wikipedia_time (valid_from_utc, valid_to_utc)`, a unique key on `(article_id, wikipedia_time WITHOUT OVERLAPS)`, and `WITH SYSTEM VERSIONING`. The application period supports half-open validity. The system period preserves earlier local copies, including the text before a local correction. [MariaDB application-time periods](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/application-time-periods) · [MariaDB bitemporal tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/bitemporal-tables)

```sql
SET @source_at = CAST('2021-06-01 00:00:00' AS DATETIME(6));
SELECT revision_id, content
FROM temporal_bitemporal_demo
WHERE article_id = 900001 AND valid_from_utc <= @source_at AND @source_at < valid_to_utc;

SELECT revision_id, content
FROM temporal_bitemporal_demo FOR SYSTEM_TIME AS OF TIMESTAMP @b_before_correction
WHERE article_id = 900001 AND valid_from_utc <= @source_at AND @source_at < valid_to_utc;
```

Both source lookups return revision `910002`. The second query returns its earlier local text. The verified constraints reject overlapping periods for one article and duplicate revision IDs in the current source projection, while system history can retain successive local copies of the same ID. Adjacent intervals are accepted. The model keeps the two clocks independent and constrains the active source intervals in MariaDB. It requires deriving, maintaining, and querying both timelines. An application-time-only variant would retain the source lookup and omit `WITH SYSTEM VERSIONING`, so it would have no local `FOR SYSTEM_TIME` query.

## C. Explicit intervals with `system_versioning_insert_history`

The [C schema](../sql/04_explicit_system_periods_demo.sql) stores `article_id` as the primary key, `revision_id` with a unique key, `content`, and two explicit `TIMESTAMP(6)` columns declared `AS ROW START` and `AS ROW END`. The insert sets those system boundaries to the synthetic source interval. The tested finite last end leaves no current row, and `ALL` shows all three bounded historical rows. [MariaDB system-versioned tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/system-versioned-tables)

```sql
-- Interpret these timestamps as UTC in this connection.
SELECT revision_id, content
FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2021-06-01 00:00:00'
WHERE article_id = 900001;
```

On MariaDB 11.8.10 with `secure_timestamp=NO`, this returned revision `910002` with `Synthetic second revision`. On a separate test instance started with `secure_timestamp=YES`, the same insert failed with error `1290` (`HY000`) because the server's timestamp policy disallows it. `system_versioning_insert_history` is enabled temporarily for the session and restored. MariaDB documents `SUPER` as allowing accounts with the `SUPER` privilege and replication threads to change the timestamp. The `REPLICATION` policy allows replication threads to do so. Verification covered `NO` and `YES`. The intended HeidiSQL account still needs verification. [MariaDB `secure_timestamp`](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#secure_timestamp)

This design lets `AS OF` take the source date directly. The system period carries source validity, so local import and correction times would need independent storage. The probe inserted an overlapping historical interval with a different end and received two rows from `AS OF`. It also inserted a repeated revision ID with a different period end despite the unique key. Both probe inserts were rolled back. This option needs separate overlap validation and revision deduplication, plus an explicit policy for closing or reopening the final period.

## Course requirement and verification

All three experiments demonstrate `FOR SYSTEM_TIME`. A uses it for local history. B shows how a local `AS OF` snapshot can be combined with a Wikipedia validity filter. C demonstrates a source date in `AS OF` by explicitly loading system periods. The implemented Time Machine uses B. The historical viewer queries source validity, and the SQL examples demonstrate `FOR SYSTEM_TIME` on the separate local history.

The MariaDB command-line client verified all three experiments on an isolated 11.8.10 server with the default `secure_timestamp=NO`, including boundary instants, missing coverage, exact contents, and the overlap and duplicate probes. A separate isolated 11.8.10 instance with `secure_timestamp=YES` confirmed that A and B still passed and C reported `BLOCKED` with an empty history. See the [README](../README.md#run-and-verify-in-heidisql) for the HeidiSQL procedure.

## Coverage and boundary cases

Each supported snapshot covers five consecutive revisions. Each interval starts at its original edit timestamp and ends at the next edit, with a finite exclusive end for the newest revision. For batch imports that end is the earlier of the API observation and the local retrieval time. The original Berlin snapshot keeps its fixed coverage on replay. Dates outside the stored range return `outside known coverage`.

The batch requires a complete, readable revision chain. It rejects missing or hidden content, unsupported sequences, and same-second timestamps, where the source dates alone cannot express distinct validity intervals. The batch skips existing snapshots and preserves their history. Incremental refresh and importing deeper history remain outside the implemented workflow. [Batch coverage and provenance](../README.md#coverage-and-provenance) · [MediaWiki revision table](https://www.mediawiki.org/wiki/Manual:Revision_table)
