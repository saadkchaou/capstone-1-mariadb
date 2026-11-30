-- Read-only verification for all stored Wikipedia snapshots.
USE capstone_main;

WITH ordered_revisions AS (
    SELECT page_id, revision_id, revision_timestamp_utc, revision_url, valid_from_utc, valid_to_utc,
           LAG(valid_to_utc) OVER (PARTITION BY page_id ORDER BY valid_from_utc) AS preceding_end
    FROM wikipedia_revision
), system_history AS (
    SELECT page_id, COUNT(*) AS system_versions
    FROM wikipedia_revision FOR SYSTEM_TIME ALL
    GROUP BY page_id
)
SELECT s.page_id, s.title, s.coverage_start_utc, s.coverage_end_utc, s.retrieved_at_utc,
       COUNT(r.revision_id) AS revisions, COALESCE(h.system_versions, 0) AS system_versions,
       IF(COUNT(DISTINCT r.revision_id) = 5 AND h.system_versions = 5
          AND MIN(r.valid_from_utc) = s.coverage_start_utc
          AND MAX(r.valid_to_utc) = s.coverage_end_utc
          AND s.coverage_end_utc <= s.retrieved_at_utc
          AND COUNT(CASE WHEN r.revision_timestamp_utc = r.valid_from_utc
                              AND r.valid_from_utc < r.valid_to_utc
                              AND (r.preceding_end IS NULL OR r.preceding_end = r.valid_from_utc)
                              AND BINARY r.revision_url = CONCAT('https://en.wikipedia.org/w/index.php?oldid=', r.revision_id)
                         THEN 1 END) = 5,
          'PASS', 'FAIL') AS result
FROM wikipedia_snapshot AS s
LEFT JOIN ordered_revisions AS r ON r.page_id = s.page_id
LEFT JOIN system_history AS h ON h.page_id = s.page_id
GROUP BY s.page_id, s.title, s.coverage_start_utc, s.coverage_end_utc, s.retrieved_at_utc, h.system_versions
ORDER BY s.title, s.page_id;
