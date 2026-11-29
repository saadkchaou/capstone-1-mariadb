# Time models for Wikipedia revision history

A historical-date query asks which Wikipedia revision was in effect at a given UTC instant. The importer records the source revision timestamp and the local retrieval timestamp independently. The options below describe database models for answering that query. This milestone leaves the database model open.

| Option | What the clock represents | Can it answer a Wikipedia historical-date query? |
| --- | --- | --- |
| Import-time system versioning | When the local database stored or changed a record. | `FOR SYSTEM_TIME AS OF` answers a local database history question. A separate query over stored Wikipedia revision timestamps can answer a source history question if enough revisions have been retained. |
| System versioning with explicit historical intervals | Wikipedia validity encoded in `ROW_START` and `ROW_END`. | In principle, `FOR SYSTEM_TIME AS OF` can select a Wikipedia revision at a covered instant once the interval-loading behavior has been verified. |
| Application-time or bitemporal periods | Wikipedia validity in an application period, with optional local system history as a second dimension. | An application-period predicate can select the Wikipedia revision at a covered instant. A bitemporal table can also show which interval the local database knew about at an earlier system time. |

## Import-time system versioning

Normal writes to a table using `WITH SYSTEM VERSIONING` record local system time. If a 2020 revision is first imported today, that write enters local system history today. `FOR SYSTEM_TIME AS OF` a 2020 instant can only read rows whose local system intervals covered that instant. A source-time query could instead select the latest stored revision at or before the requested Wikipedia timestamp, subject to coverage. A design that only updates one current row must also account for where the other source revisions are retained. [MariaDB system-versioned tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/system-versioned-tables)

## Explicit intervals with `system_versioning_insert_history`

MariaDB documents a session setting that allows explicit inserts into `ROW_START` and `ROW_END` when the `secure_timestamp` policy allows changing timestamps. A candidate design would construct a half-open interval `[revision_time, next_revision_time)` for each revision and insert those boundaries into the system period. With valid intervals and adequate coverage, an `AS OF` query could then use Wikipedia time. The system period would carry source validity, so local import and correction times would need to be recorded independently. [MariaDB system-versioned tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/system-versioned-tables) · [MariaDB `secure_timestamp`](https://mariadb.com/docs/server/server-management/variables-and-modes/server-system-variables#secure_timestamp)

Before adopting this option, test explicit inserts with MariaDB 11.8.10 and the intended account. Verify permissions, UTC conversion, the timestamp range and current-row boundary, exact transition times, overlap rejection or detection, and the result of importing the same revision again. Milestone 1 exercises ordinary system versioning only.

## Application-time and bitemporal periods

Use source validity columns such as `valid_from_utc` and `valid_to_utc` for a named application period. To find what Wikipedia showed at `t`, filter by `valid_from_utc <= t AND t < valid_to_utc` for the requested page. Define how an open final interval is represented within the chosen column types. In a bitemporal design, `FOR SYSTEM_TIME AS OF` addresses local knowledge at a second instant and the application predicate still addresses Wikipedia time. Before adopting either design, verify interval constraints, UTC handling, and how new revisions close a previous interval. [MariaDB application-time periods](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/application-time-periods) · [MariaDB bitemporal tables](https://mariadb.com/docs/server/reference/sql-structure/temporal-tables/bitemporal-tables)

## Coverage and boundary cases

Five recent revisions do not establish coverage in 2020. A reliable query needs the revision at or before the requested instant and sufficient source history to establish that no newer revision was already effective. Detect and report unknown periods if revisions are missing or hidden. Wikipedia timestamps have second precision, so multiple revisions can share a timestamp. Preserve revision IDs and source order, and define which revision is effective for a timestamp tie before deriving periods. Test just before, exactly at, and just after a transition, along with timestamp ties and dates outside known coverage. [MediaWiki revision table](https://www.mediawiki.org/wiki/Manual:Revision_table)
