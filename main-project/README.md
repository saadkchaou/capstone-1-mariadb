# System-versioned tables — Wikipedia Time Machine

## Milestone 1

This experiment inserts and updates a sample Berlin article in a MariaDB system-versioned table. MariaDB preserves the original row when the update creates a new version. The script saves `NOW(6)` after the insert and waits two seconds before updating the row, so the saved timestamp can be used to retrieve the original version.

## Run in HeidiSQL

1. Connect to MariaDB Server 11.8.10 with an account that can create the `capstone_main` database and create, drop, insert into, update, and query the demonstration table. Use a single connection with autocommit enabled.
2. Open [the demo script](sql/01_system_versioning_demo.sql) in a HeidiSQL query tab. Execute the entire script and inspect its three result grids.
3. Run [the verification script](tests/01_verify_system_versioning_demo.sql) in the same connection without reconnecting. The checks use the session variable `@berlin_original_at` set by the demo. Each grid reports the actual and expected row counts and a `PASS` or `FAIL` result that also checks the article ID, title, and exact content. All three checks should report `PASS`.

Repeat both scripts in order to reproduce the experiment. Each demo run drops and recreates `capstone_main.article_history_demo`, including its history.

## Expected results

| Query | Rows | Expected content for Berlin |
| --- | ---: | --- |
| Current record | 1 | `Berlin is the capital of Germany and one of its 16 states.` |
| `FOR SYSTEM_TIME ALL` | 2 | The original text followed by the updated text, ordered by `ROW_START`. |
| `FOR SYSTEM_TIME AS OF` the saved timestamp | 1 | `Berlin is the capital of Germany.` |

## MariaDB system time and Wikipedia revision time

MariaDB system time describes when each row version was valid in the local database. In this experiment MariaDB assigns `ROW_START` and `ROW_END` as the local insert and update occur. The `AS OF` query uses that timeline to reconstruct what the table contained at the saved instant. [MariaDB system-versioned tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/system-versioned-tables)

A Wikipedia revision timestamp records when the edit happened on Wikipedia. Loading an older revision into MariaDB today would record a local database change today. A future importer should retain the original revision timestamp as a separate field so the project can query when edits happened on Wikipedia. [MediaWiki revision table](https://www.mediawiki.org/wiki/Manual:Revision_table)
