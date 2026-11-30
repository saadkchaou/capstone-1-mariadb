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

A Wikipedia revision timestamp records when the edit happened on Wikipedia. Loading an older revision into MariaDB today would record a local database change today. The JSON importer below retains the original UTC revision timestamp for future historical-date queries. [MediaWiki revision table](https://www.mediawiki.org/wiki/Manual:Revision_table)

## Wikipedia revision importer

Use Python 3.10 or newer on Windows for the API importer. The API importer and its own unit tests use only the Python standard library. A live import needs internet access and a User-Agent with a real contact. Run the following from the repository root in PowerShell and replace the example contact with a public email address or Wikimedia user page you control. The importer also accepts `--user-agent` for a one-off override. [MediaWiki API etiquette](https://www.mediawiki.org/wiki/API:Etiquette)

```powershell
py --version
py -m unittest discover -s main-project/tests -p 'test_import_wikipedia_revisions.py' -v
$env:WIKIPEDIA_USER_AGENT = 'CapstoneWikipediaTimeMachine/0.1 (contact: replace-me@example.org)'
py main-project/scripts/import_wikipedia_revisions.py
```

Berlin is the default. Pass `--title 'Bremen'` for a different English Wikipedia article. Each run fetches up to five public main-slot wikitext revisions, newest first, in one request. The request uses `maxlag=5` and a 20-second socket timeout. Transient failures can be retried twice, sequentially with backoff and the server’s `Retry-After` delay. If the server asks for a wait longer than 60 seconds, the script exits and leaves any previous snapshot in place. [MediaWiki revisions API](https://www.mediawiki.org/wiki/API:Revisions) · [MediaWiki maxlag](https://www.mediawiki.org/wiki/Manual:Maxlag_parameter)

### Reproduce the original Berlin snapshot

The original verified import fetched these five revisions of **Berlin** (English Wikipedia page ID `3354`), newest first. The timestamps are the original UTC edit times returned by MediaWiki. [Original API request](https://en.wikipedia.org/w/api.php?action=query&prop=revisions&rvprop=ids%7Ctimestamp%7Ccontent%7Ccontentmodel&rvslots=main&format=json&formatversion=2&maxlag=5&titles=Berlin&redirects=1&rvlimit=5&rvdir=older)

| Revision ID | Original UTC timestamp |
| --- | --- |
| `1388584169` | `2026-11-28T22:37:13Z` |
| `1388160880` | `2026-11-26T21:23:49Z` |
| `1388037347` | `2026-11-26T11:23:36Z` |
| `1387871196` | `2026-11-25T20:43:34Z` |
| `1386445498` | `2026-11-18T16:12:32Z` |

After setting `WIKIPEDIA_USER_AGENT` as shown above, run this command from the repository root. It requests the recorded revisions by ID, so newer edits do not affect the selection. Verify that the output reports page `3354` and the same five IDs in the listed order, then compare the saved UTC timestamps with the table above.

```powershell
py main-project/scripts/import_wikipedia_revisions.py --revision-ids 1388584169 1388160880 1388037347 1387871196 1386445498
```

### Verify and replay a snapshot

The script prints the exact revision IDs and API request URL. These PowerShell commands read the saved snapshot and show its provenance, revision count, UTC timestamps, and links without printing the full wikitext.

```powershell
$snapshot = Get-Content -Raw -Encoding UTF8 main-project/data/wikipedia-revisions.json | ConvertFrom-Json
$snapshot | Format-List page_id, title, retrieved_at_utc, source_url
$snapshot.revisions.Count
$snapshot.revisions | Format-Table revision_id, revision_timestamp_utc, revision_url -AutoSize
```

Expect five distinct revision IDs for Berlin. A new edit can change which five revisions are latest. To fetch the exact listed revisions again, run the command below and verify that it prints the same IDs in the same order. Keep a copy of the original JSON if you want to preserve its retrieval metadata. Replay depends on those revisions remaining publicly accessible.

```powershell
$ids = @($snapshot.revisions | ForEach-Object { $_.revision_id })
py main-project/scripts/import_wikipedia_revisions.py --revision-ids @ids
```

### JSON schema and provenance

Each successful run replaces `main-project/data/wikipedia-revisions.json` with a UTF-8 snapshot. Generated JSON is ignored by Git. The root object has these fields.

| Field | Meaning |
| --- | --- |
| `schema_version` | Integer `1` for the format described here. |
| `source_url` | Exact English Wikipedia Action API request URL, including the query parameters. |
| `retrieved_at_utc` | UTC retrieval timestamp in `YYYY-MM-DDTHH:MM:SSZ` format. |
| `page_id`, `title` | Numeric MediaWiki page ID and resolved article title. |
| `revisions` | Array of revision objects in API order for a latest query or argument order for a replay. |

Each revision object contains an integer `revision_id`, the original `revision_timestamp_utc` as returned by MediaWiki (`YYYY-MM-DDTHH:MM:SSZ`), the raw main-slot wikitext string `content`, and a `revision_url` pointing to its permanent Wikipedia revision. The original revision time and the retrieval time are recorded independently.

The importer stops if a selected revision has missing, hidden, or non-wikitext main-slot content. The small snapshot covers only the returned revisions and contains raw wikitext rather than rendered HTML, media, or a full article history. This milestone writes JSON locally. The MariaDB design for historical-date queries is still under investigation. See [time-model options](docs/time-model-options.md) for the candidates.

Wikipedia text generally carries CC BY-SA 4.0 terms, with additional conditions or exceptions for some material. Before sharing or publishing a snapshot or rendered text, credit Wikipedia contributors using the article and revision links, include the applicable license, and indicate any changes. Check separate licenses for any media you later use. [Wikimedia Foundation Terms of Use](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use#7._Licensing_of_Content)

## Temporal model experiments

These experiments use **MariaDB Server 11.8.10** and three synthetic revisions dated 2020, 2021, and 2023. They demonstrate possible historical models independently of the Wikipedia importer. Each demo recreates only its own `temporal_*_demo` table in `capstone_main`. The source intervals use UTC with inclusive starts and exclusive ends. In B and C, source coverage ends at `2024-01-01 00:00:00` UTC.

### Run and verify in HeidiSQL

1. Connect to your MariaDB 11.8.10 development server. Use a single connection with autocommit enabled and no open transaction. The account needs permission to create `capstone_main` if needed and to create, drop, insert into, update, and read the demo tables.
2. Run `SELECT VERSION(), @@GLOBAL.secure_timestamp;` in a query tab and record both values. Experiment C reports the policy again with its result.
3. Load each file below into the HeidiSQL query editor and press **F9** with no text selected to run the entire file. Run each demo before its verification file, in the order shown, without reconnecting. Keep the `DELIMITER` lines in the files that use compound statements. The verification files reuse session variables set by the demos. [HeidiSQL query editor help](https://www.heidisql.com/help.php#query)

| Order | Demo, then verification | Expected result |
| --- | --- | --- |
| 1–2 | [A demo](sql/02_import_time_demo.sql), [A verification](tests/02_verify_import_time_demo.sql) | `ALL` shows three versions with local write timestamps. A 2021 `AS OF` query returns no rows. The saved instant after the first local write returns revision `910001`. Expect 7 `PASS` rows. |
| 3–4 | [B demo](sql/03_bitemporal_demo.sql), [B verification](tests/03_verify_bitemporal_demo.sql) | The 2021 source date returns revision `910002`. An earlier local `AS OF` snapshot returns the original stored text and a current query returns its corrected copy. `ALL` shows four local versions. The overlap and duplicate probes are rejected. Expect 13 `PASS` rows. |
| 5–6 | [C demo](sql/04_explicit_system_periods_demo.sql), [C verification](tests/04_verify_explicit_system_periods_demo.sql) | With a permitted policy and account, `LOADED` is followed by three historical rows and a 2021 `AS OF` lookup of revision `910002`. Expect 12 `PASS` rows, including checks that demonstrate the overlap and duplicate hazards. If the explicit insert is blocked, expect `BLOCKED` with the MariaDB error and a `SKIP` row from verification. |

The verifiers check revision IDs and exact text as well as row counts. They exercise boundary instants, missing coverage, and the difference between the source and system clocks. The constraint probes run inside transactions and roll back. Repeat the six files in the same order to reproduce the checks. Experiment C temporarily changes the history-insert flag for its own session and reports the exact database error if the current policy or account blocks it. Keep the server policy as configured.

These prototypes use finite synthetic coverage. A real design still needs rules for history gaps, same-second revisions, and the final interval. See [time-model options](docs/time-model-options.md) for what each design can answer and where it uses `FOR SYSTEM_TIME`.

## Milestone 2B.2 — Load Wikipedia snapshots into MariaDB

The loader applies Experiment B to real revisions. `wikipedia_snapshot` stores one accepted snapshot per page, with the title, source API URL, retrieval timestamp, and known coverage. `wikipedia_revision` stores each revision ID, original UTC timestamp, wikitext, and permanent URL. Its `PERIOD FOR wikipedia_time` and `WITHOUT OVERLAPS` key prevent overlapping source intervals within a page. `WITH SYSTEM VERSIONING` adds the separate MariaDB write timeline. The tables use InnoDB and `utf8mb4`. [MariaDB bitemporal tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/bitemporal-tables)

### Set up MariaDB and Python

1. In HeidiSQL, connect to MariaDB Server **11.8.10**. Open [05_wikipedia_snapshot_schema.sql](sql/05_wikipedia_snapshot_schema.sql) in a query tab and press **F9** with no text selected. The script can be rerun and keeps existing data. Use an account with schema creation privileges for setup. The loader account needs `SELECT` and `INSERT` on `capstone_main.wikipedia_snapshot` and `capstone_main.wikipedia_revision`.
2. From the repository root in VS Code PowerShell, install the pinned PyMySQL driver with Python 3.13. The plain dependency supports the usual MariaDB password account. Accounts using optional authentication plugins may need the appropriate PyMySQL extra. [PyMySQL installation and authentication](https://pypi.org/project/PyMySQL/1.1.2/)

```powershell
py -3.13 -m pip install -r main-project/requirements.txt
py -3.13 -m unittest discover -s main-project/tests -p 'test_*.py' -v

$env:WIKIPEDIA_DB_HOST = '127.0.0.1'
$env:WIKIPEDIA_DB_PORT = '3306'
$dbCredential = Get-Credential -Message 'MariaDB account for capstone_main'
$env:WIKIPEDIA_DB_USER = $dbCredential.UserName
$env:WIKIPEDIA_DB_PASSWORD = $dbCredential.GetNetworkCredential().Password
```

Host and port default to `127.0.0.1` and `3306`. Set them to your local MariaDB connection values. The loader reads the credentials from the current PowerShell process. After using it, clear the password with `Remove-Item Env:WIKIPEDIA_DB_PASSWORD`.

### Replay Berlin, load, and verify

Set `WIKIPEDIA_USER_AGENT` to a descriptive agent with a real contact, as shown in [the importer setup](#wikipedia-revision-importer). The command below replays the [original verified Berlin snapshot](#reproduce-the-original-berlin-snapshot). The API importer's `--title Berlin` command fetches the latest revisions at execution time and can yield a different set.

```powershell
py -3.13 main-project/scripts/import_wikipedia_revisions.py --revision-ids 1388584169 1388160880 1388037347 1387871196 1386445498
py -3.13 main-project/scripts/load_wikipedia_snapshot.py load
py -3.13 main-project/scripts/load_wikipedia_snapshot.py load
```

The first load for a page reports `inserted: 5`, `unchanged: 0`, `rejected: 0`. The second reports `inserted: 0`, `unchanged: 5`, `rejected: 0`. The loader compares the title, coverage, and all revision fields and writes only on the first import. It retains the first accepted retrieval provenance when replay produces the same records and coverage. A partial or incompatible snapshot is rejected as a unit. The process exits with code `1` on failure. A malformed JSON file may have an unknown rejected-record count.

In HeidiSQL, run [05_verify_wikipedia_snapshot.sql](tests/05_verify_wikipedia_snapshot.sql) after each load. Expect **15 `PASS`** rows. It verifies five current revisions and five total MariaDB system versions, the precise source boundaries, the revision URLs, and SHA-256 hashes of the verified wikitext. Then run [06_verify_wikipedia_constraints.sql](tests/06_verify_wikipedia_constraints.sql) with no open transaction. Expect **3 `PASS`** rows for overlap rejection, duplicate rejection, and rollback of a partially written snapshot. This check uses synthetic probe rows and rolls them back. Keep the `DELIMITER` statements when running it in HeidiSQL.

### Query historical Wikipedia dates

```powershell
py -3.13 main-project/scripts/load_wikipedia_snapshot.py query --page-id 3354 --at '2026-11-25T20:43:34Z'
py -3.13 main-project/scripts/load_wikipedia_snapshot.py query --title 'Berlin' --at '2026-11-25T20:43:33.999999Z'
py -3.13 main-project/scripts/load_wikipedia_snapshot.py query --page-id 3354 --at '2026-11-29T16:42:30Z'
```

The first command returns revision `1387871196`, the second returns `1386445498`, and the last reports `outside known coverage`. A match includes the original UTC timestamp, imported article title, full wikitext, and permanent revision URL. Title lookup uses the exact imported title, and timestamps require `Z` with optional microseconds. [06_query_wikipedia_history.sql](sql/06_query_wikipedia_history.sql) provides the HeidiSQL equivalent by page ID and shows `FOR SYSTEM_TIME ALL` and `AS OF` on the local write timeline. The source-date query uses `valid_from_utc <= t AND t < valid_to_utc`. MariaDB `AS OF` answers when the local database recorded the revisions.

### Known coverage and attribution

Each supported snapshot contains five consecutive revisions. Each interval starts at the revision's original UTC timestamp and ends at the next revision timestamp. For a latest-five request, the final end is the recorded retrieval time. The original Berlin set is capped at its verified original observation, `2026-11-29T16:42:30Z`, or the snapshot retrieval time if earlier. Replaying the five IDs later provides the same revision content without evidence about edits after the original observation. The loader accepts pinned requests only for this verified set because the JSON schema has no parent revision IDs to establish contiguity for arbitrary picks.

The original Berlin coverage is `[2026-11-18T16:12:32Z, 2026-11-29T16:42:30Z)`. Dates outside that interval and pages with no imported snapshot report `outside known coverage`. The loader rejects same-second revision sets because the JSON cannot establish distinct source durations at that precision. The current workflow supports one accepted snapshot per page and assumes the original latest-five API response is trusted. Updates across snapshots, history gaps, historical page titles, and replay of other pinned sets remain outside this milestone.

Keep the raw JSON and credentials local. When redistributing the wikitext or a rendered revision, credit the Wikipedia contributors, retain the permanent revision URL, state the applicable license, and indicate changes. [Wikimedia Foundation Terms of Use](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use#7._Licensing_of_Content)

## Milestone 3A — Local Wikipedia Time Machine

The Flask interface reads the existing `capstone_main.wikipedia_snapshot` and `wikipedia_revision` tables using the same historical lookup as the CLI. The article list comes from imported snapshots. Use a MariaDB account with `SELECT` on both tables. If the tables or data are missing, follow the [schema setup and import instructions](#set-up-mariadb-and-python) first.

From the repository root in VS Code PowerShell, install the dependencies and start the app. Use the same database settings as the loader. Host and port default to `127.0.0.1` and `3306` for the MariaDB connection.

```powershell
py -3.13 -m pip install -r main-project/requirements.txt
$env:WIKIPEDIA_DB_HOST = '127.0.0.1'
$env:WIKIPEDIA_DB_PORT = '3306'
$dbCredential = Get-Credential -Message 'Read-only MariaDB account for capstone_main'
$env:WIKIPEDIA_DB_USER = $dbCredential.UserName
$env:WIKIPEDIA_DB_PASSWORD = $dbCredential.GetNetworkCredential().Password
py -3.13 main-project/scripts/wikipedia_time_machine.py
```

Open [http://127.0.0.1:5000/](http://127.0.0.1:5000/). The server binds to loopback with debug mode disabled. Press **Ctrl+C** to stop it, then clear the password with `Remove-Item Env:WIKIPEDIA_DB_PASSWORD`. Flask's development server is intended for local use. [Flask development server](https://flask.palletsprojects.com/en/stable/server/)

1. Select an article, enter a date and time in **UTC**, and click **Find revision**. Enter seconds to test an exact boundary. When a browser omits zero seconds, the server interprets them as `00`.
2. With the original Berlin snapshot loaded, enter `2026-11-25 20:43:33` to see revision `1386445498`. Enter `2026-11-25 20:43:34` to see revision `1387871196`. The result shows its original edit timestamp, permanent link, and an escaped lead excerpt. Expand **Inspect full raw wikitext** to read the complete source.
3. Enter `2026-11-29 16:42:30` UTC to see **Outside known coverage**. The original snapshot covers times from `2026-11-18 16:12:32` inclusive to `2026-11-29 16:42:30` exclusive. The displayed range comes from MariaDB and may differ for other snapshots.

The excerpt strips some wikitext markup, including templates and references, and displays the result as plain text. Full Wikipedia rendering, media, and historical dates beyond the loaded coverage remain outside this milestone. Wikipedia edit time controls the lookup. MariaDB system time records when the revision data was stored locally. Attribution and the exact revision link are shown with each result.

Run the offline backend and Flask tests together after installing dependencies:

```powershell
py -3.13 -m unittest discover -s main-project/tests -p 'test_*.py' -v
```

The Flask tests use the Flask test client and a mocked database connection. They cover the article list, UTC lookup and exact boundaries, missing coverage, invalid requests, database errors, and escaping. The browser walkthrough uses your locally imported snapshot.

## Milestone 3B.1 — Import multiple articles

[The article list](wikipedia-articles.txt) selects 14 English-language articles about European capitals. Berlin checks that the original five-revision snapshot stays in place. The remaining capitals provide distinct pages for the demonstration. An optional `--titles` argument accepts another UTF-8 file with one title per line. Blank lines and lines starting with `#` are ignored.

### Run the batch on Windows

Set up the existing schema as described above and use an account with `SELECT` and `INSERT` on the two Wikipedia tables. Run these commands from the repository root in VS Code PowerShell. Use your MariaDB port if it differs from `3306`. Provide a descriptive Wikipedia API User-Agent with a real contact. [MediaWiki API etiquette](https://www.mediawiki.org/wiki/API:Etiquette)

```powershell
py -3.13 -m pip install -r main-project/requirements.txt
$env:WIKIPEDIA_DB_HOST = '127.0.0.1'
$env:WIKIPEDIA_DB_PORT = '3306'
$dbCredential = Get-Credential -Message 'MariaDB account for capstone_main'
$env:WIKIPEDIA_DB_USER = $dbCredential.UserName
$env:WIKIPEDIA_DB_PASSWORD = $dbCredential.GetNetworkCredential().Password
$env:WIKIPEDIA_USER_AGENT = Read-Host 'Descriptive Wikipedia User-Agent with a real contact'
py -3.13 main-project/scripts/import_wikipedia_batch.py
```

Credentials are read from the current process environment. When finished, clear the password with `Remove-Item Env:WIKIPEDIA_DB_PASSWORD`.

The batch resolves titles through the English Wikipedia Action API, fetches sequentially with a two-second pause between articles, and reuses the single importer’s User-Agent, `maxlag`, timeout, and retry handling. It validates each article independently and loads the snapshot in one transaction. The command prints one JSON report per title and final counts for `inserted`, `already_imported`, `skipped`, and `failed`. An `inserted` report includes the revision IDs, UTC coverage, and local JSON path. A failed article gives the command exit code `1`, and the remaining articles are still processed.

Run the same command again to retry failed titles. **Already imported / not refreshed** reports a catalog match. The batch leaves the stored revisions and provenance alone. It checks known titles before requesting Wikipedia and checks resolved page IDs again before insertion. Skipped records include repeated unresolved titles, pages outside the article namespace, and Berlin if its original snapshot is absent. For a missing Berlin snapshot, use the [original Berlin replay](#reproduce-the-original-berlin-snapshot) followed by the [single-snapshot loader](#replay-berlin-load-and-verify).

### Verify the database and viewer

In HeidiSQL, run [07_verify_wikipedia_batch.sql](tests/07_verify_wikipedia_batch.sql). It should show `PASS` for each stored page with five distinct revisions, five system versions, contiguous source periods, and the corresponding permanent revision URLs. On a database containing only the original Berlin snapshot, a fully successful run adds 13 pages and 65 revisions, for 14 pages and 70 revisions total. Run [05_verify_wikipedia_snapshot.sql](tests/05_verify_wikipedia_snapshot.sql) for the original Berlin IDs, content hashes, and fixed coverage. Run the batch again and repeat both verifiers to confirm the counts remain the same.

Start Flask with the [Milestone 3A instructions](#milestone-3a--local-wikipedia-time-machine) using the same MariaDB host and port.

Open [http://127.0.0.1:5000/](http://127.0.0.1:5000/), select a newly imported capital, and submit its displayed coverage start in UTC. The revision should match the first ID in that article's `inserted` report. Try the coverage end to confirm the viewer reports **Outside known coverage**. Repeat with another article to check that each page uses its own source timeline.

Run the offline tests with `py -3.13 -m unittest discover -s main-project/tests -p 'test_*.py' -v`. The batch tests mock both the API and MariaDB operations. The SQL verification runs against your loaded database.

### Coverage and provenance

For each new page, the API response must provide five distinct readable wikitext revisions. Each newer revision must link to the previous returned revision through its parent ID, and the newest must match the API's reported latest revision ID. Same-second revisions, incomplete content, and unsupported sequences fail validation. The final interval ends at the earlier of the API's UTC observation time and the local retrieval timestamp. Coverage starts at the oldest returned edit and ends exclusively at that bound. These are recent snapshots based on what the API reported. An older or later date remains outside known coverage. [MediaWiki revisions API](https://www.mediawiki.org/wiki/API:Revisions)

Validated snapshots go to Git-ignored `main-project/data/batch/run-*/` directories. They retain the exact API URL, the API observation and parent IDs, original edit timestamps, raw wikitext, and permanent revision links. The database stores the exact request URL, local retrieval timestamp, and source coverage independently of MariaDB system time. The title list reproduces the workflow, while Wikipedia edits can change the revisions returned by future runs. Preserve the local JSON if you need the exact evidence for a run. When sharing excerpts or revisions, credit Wikipedia contributors, link to the permanent revision, identify any changes, and include the applicable license. [Wikimedia Foundation Terms of Use](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use#7._Licensing_of_Content)

## Milestone 4A — System-time storage benchmark

The benchmark compares an ordinary InnoDB table, an unpartitioned system-versioned table, and a system-versioned table with `p_history HISTORY` and `p_current CURRENT`. Each design uses the same synthetic rows, indexes, and updates. Updating a system-versioned row retains its former contents, so history grows even when the number of current rows stays constant. `PARTITION BY SYSTEM_TIME` separates these row sets so you can inspect and manage history independently. [MariaDB system-versioned tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/system-versioned-tables)

Run against MariaDB Server 11.8.10. Use an account with `CREATE`, `SELECT`, `INSERT`, and `UPDATE` on `capstone_benchmark.*`. An explicit reset also requires `DROP` there. The Python runner executes [the setup SQL](sql/08_system_time_storage_setup.sql) automatically. You can also run it in HeidiSQL to create the database and empty tables ahead of time.

From the repository root in VS Code PowerShell:

```powershell
py -3.13 -m pip install -r main-project/requirements.txt
$env:WIKIPEDIA_DB_HOST = '127.0.0.1'
$env:WIKIPEDIA_DB_PORT = '3306'
$benchmarkCredential = Get-Credential -Message 'MariaDB account for capstone_benchmark'
$env:WIKIPEDIA_DB_USER = $benchmarkCredential.UserName
$env:WIKIPEDIA_DB_PASSWORD = $benchmarkCredential.GetNetworkCredential().Password
py -3.13 main-project/scripts/benchmark_system_time_storage.py --rows 1000 --rounds 5 --payload-bytes 512
```

The runner refuses a populated benchmark table unless you provide `--reset`. That flag replaces only the three named benchmark tables after checking their ownership and definitions. To take two independent measurements at the same workload, explicitly run:

```powershell
py -3.13 main-project/scripts/benchmark_system_time_storage.py --rows 1000 --rounds 5 --payload-bytes 512 --reset --repetitions 2
py -3.13 -m unittest discover -s main-project/tests -p 'test_*.py' -v
```

Each completed repetition writes a new JSON file under `main-project/data/benchmarks/`. It records the exact run dates, configuration, server settings, row counts, allocated table and partition bytes, and update times. Use [the methodology and results guide](docs/system-time-storage-benchmark.md) to verify the latest run in HeidiSQL and capture figures for your report. `DATA_LENGTH` and `INDEX_LENGTH` are InnoDB page-based estimates of allocated storage. They cannot establish exact filesystem usage or savings. [MariaDB table storage metadata](https://mariadb.com/docs/server/reference/sql-statements/administrative-sql-statements/show/show-table-status)

The experiment measures MariaDB system time, which follows local database writes. The Time Machine uses separate source validity intervals to decide which Wikipedia revision was in effect on a historical edit date. The benchmark uses its own database and synthetic workload.
