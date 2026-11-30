# [Area 3 — System-versioned tables: History for Free](https://mariadb.org/bachelor_hackathon_2026-09/)

**Wikipedia Time Machine**

This Constructor University Capstone Project I for the MariaDB Foundation is a local viewer for historical English Wikipedia revisions. Choose an article and a UTC date to see the revision that was valid within the imported snapshot. The project was developed against **MariaDB Server 11.8.10**.

## What was built

- **Real Wikipedia data.** The verified batch contained 14 articles and 70 revisions, with five consecutive revisions per article. The importer records original UTC edit timestamps, permanent revision links, the source API request, retrieval time, and the bounds of known coverage. [Article list](main-project/wikipedia-articles.txt)
- **MariaDB-enforced history.** Application-time periods and a `WITHOUT OVERLAPS` key prevent overlapping source intervals for the same article. `WITH SYSTEM VERSIONING` preserves earlier versions of locally changed rows. [Schema](main-project/sql/05_wikipedia_snapshot_schema.sql)
- **Read-only Flask viewer.** The local interface lists imported articles and displays a lead excerpt, expandable raw wikitext, the original revision link, and the known coverage range. [Viewer instructions](main-project/README.md#milestone-3a--local-wikipedia-time-machine)
- **Storage experiment.** A separate synthetic benchmark compares ordinary, system-versioned, and `SYSTEM_TIME`-partitioned InnoDB tables. [Benchmark methodology](main-project/docs/system-time-storage-benchmark.md)

## Why MariaDB uses two timelines

**Wikipedia edit time** describes when a revision took effect on Wikipedia. The viewer selects the row whose application-time interval contains the requested UTC time using `valid_from_utc <= t AND t < valid_to_utc`. If there is no coverage for that date, the viewer reports **Outside known coverage**.

**MariaDB system time** describes when a row version was visible in the local database. For example, importing an older revision today preserves its original Wikipedia edit date while its local system history begins with the import. `FOR SYSTEM_TIME AS OF` can reconstruct what the local database held at a past instant. Using both timelines makes the schema bitemporal. [Historical query examples](main-project/sql/06_query_wikipedia_history.sql) · [MariaDB bitemporal tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/bitemporal-tables)

## Repository structure

| Path | Contents |
| --- | --- |
| [`starter/`](starter/) | SQL Features That Save Code exercises and UUID storage comparison. |
| [`main-project/sql/`](main-project/sql/) | Wikipedia schema, historical query examples, and temporal and storage experiments. |
| [`main-project/scripts/`](main-project/scripts/) | Wikipedia importers, database loader, Flask entry point, and benchmark runner. |
| [`main-project/tests/`](main-project/tests/) | Offline Python tests and MariaDB verification SQL. |
| [`main-project/templates/`](main-project/templates/) and [`static/`](main-project/static/) | Viewer templates and browser assets. |
| [`main-project/data/`](main-project/data/) | Local snapshot JSON and benchmark output generated at run time and ignored by Git. |
| [`main-project/docs/`](main-project/docs/) | Temporal design experiments and benchmark methodology. |

## Quick start

Use **MariaDB Server 11.8.10**, **Windows PowerShell**, and **Python 3.13**. Start MariaDB, then run the [schema setup SQL](main-project/sql/05_wikipedia_snapshot_schema.sql) in HeidiSQL with an account allowed to create the database and tables. A fresh checkout needs the import steps below to generate the JSON and populate `capstone_main`.

From the repository root, install the dependencies and configure the current PowerShell session. The loader account needs `SELECT` and `INSERT` on both Wikipedia tables. Adjust the host and port for your server.

```powershell
py -3.13 -m pip install -r main-project/requirements.txt
$env:WIKIPEDIA_DB_HOST = '127.0.0.1'
$env:WIKIPEDIA_DB_PORT = '3306'
$dbCredential = Get-Credential -Message 'MariaDB account for capstone_main'
$env:WIKIPEDIA_DB_USER = $dbCredential.UserName
$env:WIKIPEDIA_DB_PASSWORD = $dbCredential.GetNetworkCredential().Password
$env:WIKIPEDIA_USER_AGENT = Read-Host 'Descriptive Wikipedia User-Agent with a real contact'

py -3.13 main-project/scripts/import_wikipedia_revisions.py --revision-ids 1388584169 1388160880 1388037347 1387871196 1386445498
py -3.13 main-project/scripts/load_wikipedia_snapshot.py load
py -3.13 main-project/scripts/import_wikipedia_batch.py
```

The first two import commands reproduce the original Berlin snapshot. The batch fetches the latest eligible revisions for the remaining titles, so those revision IDs and coverage can vary between runs. [Berlin replay details](main-project/README.md#reproduce-the-original-berlin-snapshot) · [Batch instructions](main-project/README.md#milestone-3b1--import-multiple-articles)

Start Flask with the configured credentials. A separate viewer account needs only `SELECT` on both tables.

```powershell
py -3.13 main-project/scripts/wikipedia_time_machine.py
```

Open [http://127.0.0.1:5000/](http://127.0.0.1:5000/) and look up Berlin at **2026-11-25 20:43:34 UTC**. The original snapshot should return revision `1387871196`. Stop Flask with **Ctrl+C**, then run the offline tests.

```powershell
py -3.13 -m unittest discover -s main-project/tests -p 'test_*.py' -v
```

## Verification and evaluation evidence

- **Automated tests** cover import validation, rollback and repeat behavior, historical boundaries, Flask routes, and benchmark safety. The tests run offline. [Python and SQL tests](main-project/tests/)
- **MariaDB verification** checks Berlin's original IDs, content hashes, and coverage, as well as overlap and duplicate rejection, rollback, and consistency across the imported batch. [Berlin verifier](main-project/tests/05_verify_wikipedia_snapshot.sql) · [Constraint verifier](main-project/tests/06_verify_wikipedia_constraints.sql) · [Batch verifier](main-project/tests/07_verify_wikipedia_batch.sql)
- **Temporal experiments** compare import-time system versioning, bitemporal periods, and explicit historical system periods using synthetic data. The implemented viewer uses the bitemporal design from Experiment B. [Time model experiments](main-project/docs/time-model-options.md)
- **Storage growth and partitioning.** The benchmark measures exact row counts, estimated InnoDB allocation, and update-plus-commit time after an identical workload across three designs. In the documented workload, current row counts stayed constant while the system-versioned tables retained more versions and allocated more space. The tested current-only plan selected the current partition, while the history-inclusive plan selected both. The plan shows partition selection for those queries. [Methodology and results guide](main-project/docs/system-time-storage-benchmark.md) · [Benchmark verification SQL](main-project/tests/08_verify_system_time_storage.sql)

## Known limitations

- Each snapshot holds five consecutive revisions per article. Dates beyond its known source coverage are unavailable, and the importer skips pages that already have a snapshot.
- The viewer displays a lead excerpt and full raw wikitext. Full Wikipedia HTML rendering and historical diffs are outside the current scope.
- InnoDB `DATA_LENGTH` and `INDEX_LENGTH` are page-based allocation estimates. Exact disk usage and query speedups would need separate measurements.

## Starter project — SQL Features That Save Code

The [detailed starter guide](starter/README.md) includes the SQL examples, methodology, measured results, and reproduction steps.

Run these SQL scripts in order in HeidiSQL against MariaDB 11.8.10. They generate their own test data and recreate their demonstration tables in `capstone_starter`.

1. [`INSERT ... RETURNING`](starter/sql/01_returning.sql) reduced the insert-and-retrieve operation from two statements to one, a 50% reduction for the example.
2. [Native `UUID` versus `CHAR(36)`](starter/sql/02_uuid_comparison.sql) stored the same logical UUID in both forms. MariaDB's native UUID uses a 16-byte representation, compared with 36 bytes for the textual form in a single-byte character encoding, before table and index overhead. [MariaDB UUID documentation](https://mariadb.com/docs/server/reference/data-types/string-data-types/uuid-data-type)
3. [UUID allocation benchmark](starter/sql/03_uuid_benchmark.sql) reported **528 KB for native UUID and 1,552 KB for `CHAR(36)`** in each of two runs with 10,000 rows per table. That is about 66% less reported InnoDB allocation for this workload. The experiments measured statement count and allocation. Query execution speed was outside their scope.

## References and further documentation

- [Detailed main-project README](main-project/README.md) covers setup, provenance, historical queries, and benchmark reproduction.
- [AI-use record](AI-usage.md) documents AI assistance, verification evidence, and outstanding prompt references.
- [MariaDB system-versioned tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/system-versioned-tables) covers `FOR SYSTEM_TIME` and history partitioning.
- [MariaDB application-time periods](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/application-time-periods) covers period constraints and `WITHOUT OVERLAPS`.
- [MariaDB `INSERT ... RETURNING`](https://mariadb.com/docs/server/reference/sql-statements/data-manipulation/inserting-loading-data/insertreturning) documents the starter's insert-and-retrieve statement.
