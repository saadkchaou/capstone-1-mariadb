# Time models for Wikipedia revision history

A historical-date query asks which Wikipedia revision was in effect at a given UTC instant. The importer records the source revision timestamp and the local retrieval timestamp independently. The three SQL experiments use synthetic revision IDs, dates, and text. They exercise MariaDB 11.8.10 without importing any Wikipedia data. The final database model remains open.

Run the query examples after the corresponding demo in the same connection, with `capstone_main` selected and the session time zone set to `'+00:00'`.

| Option | What the clock represents | How it uses `FOR SYSTEM_TIME` |
| --- | --- | --- |
| A. Import-time system versioning | Local database writes. The source revision timestamp is a regular column. | `AS OF` retrieves an earlier local state. An independent source-time query would have to examine the source dates of retained revisions, for example with `ALL`. |
| B. Bitemporal periods | Source validity in an application period and local database history in the system period. | A predicate on the application period handles the Wikipedia date. `AS OF` can be combined with that predicate to choose an earlier local view. |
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

All three experiments use `FOR SYSTEM_TIME`. A uses it for local history. B combines a local `AS OF` snapshot with a Wikipedia validity filter. C is the only experiment here where `FOR SYSTEM_TIME AS OF` directly takes the Wikipedia historical date. Confirm which behavior the course evaluator expects before choosing a model.

The MariaDB command-line client verified all three experiments on an isolated 11.8.10 server with the default `secure_timestamp=NO`, including boundary instants, missing coverage, exact contents, and the overlap and duplicate probes. A separate isolated 11.8.10 instance with `secure_timestamp=YES` confirmed that A and B still passed and C reported `BLOCKED` with an empty history. See the [README](../README.md#run-and-verify-in-heidisql) for the HeidiSQL procedure.

## Coverage and boundary cases

Five recent revisions do not establish coverage in 2020. A reliable query needs the revision at or before the requested instant and enough source history to establish that no newer revision was already effective. Define how the loader will record unknown periods when revisions are missing or hidden. Wikipedia timestamps have second precision, so preserve revision IDs and source order and define how to resolve same-second ties before deriving periods. The final model also needs a coverage policy for the most recent revision and an idempotent way to ingest additional revisions and corrections. [MediaWiki revision table](https://www.mediawiki.org/wiki/Manual:Revision_table)
