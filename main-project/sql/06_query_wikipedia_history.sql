-- Edit the page ID and source instant, then run in a HeidiSQL query tab.
USE capstone_main;
SET @wiki_page_id = 3354;
SET @wiki_source_at = CAST('2026-11-25 20:43:34' AS DATETIME(6));

SELECT IF(r.revision_id IS NULL, 'outside known coverage', 'found') AS status,
       @wiki_page_id AS page_id, s.title, @wiki_source_at AS requested_at_utc,
       s.coverage_start_utc, s.coverage_end_utc,
       r.revision_id, r.revision_timestamp_utc, r.content, r.revision_url
FROM (SELECT @wiki_page_id AS page_id) AS requested
LEFT JOIN wikipedia_snapshot AS s ON s.page_id = requested.page_id
LEFT JOIN wikipedia_revision AS r ON r.page_id = s.page_id
    AND s.coverage_start_utc <= @wiki_source_at AND @wiki_source_at < s.coverage_end_utc
    AND r.valid_from_utc <= @wiki_source_at AND @wiki_source_at < r.valid_to_utc;

-- System time tracks when MariaDB stored the rows. Use UTC for its TIMESTAMPs.
SET @wiki_previous_time_zone = @@SESSION.time_zone;
SET SESSION time_zone = '+00:00';

SELECT revision_id, revision_timestamp_utc, valid_from_utc, valid_to_utc,
       ROW_START AS local_row_start_utc, ROW_END AS local_row_end_utc
FROM wikipedia_revision FOR SYSTEM_TIME ALL
WHERE page_id = @wiki_page_id
ORDER BY valid_from_utc, ROW_START;

SET @wiki_local_at = NOW(6);
SELECT @wiki_local_at AS local_as_of_utc, revision_id, revision_timestamp_utc
FROM wikipedia_revision FOR SYSTEM_TIME AS OF TIMESTAMP @wiki_local_at
WHERE page_id = @wiki_page_id
ORDER BY valid_from_utc;

SET SESSION time_zone = @wiki_previous_time_zone;
