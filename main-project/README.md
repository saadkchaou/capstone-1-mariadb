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

Use Python 3.10 or newer on Windows. The importer and tests use only the Python standard library, so no `pip` install is needed. A live import needs internet access and a User-Agent with a real contact. Run the following from the repository root in PowerShell and replace the example contact with a public email address or Wikimedia user page you control. The importer also accepts `--user-agent` for a one-off override. [MediaWiki API etiquette](https://www.mediawiki.org/wiki/API:Etiquette)

```powershell
py --version
py -m unittest discover -s main-project/tests -p 'test_*.py' -v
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
