-- Run after Experiment A in the same connection.
USE capstone_main;
SET @a_test_time_zone = @@SESSION.time_zone;
SET SESSION time_zone = '+00:00';

SELECT 'A: three source revisions recorded in the local write window' AS verification,
       COUNT(*) AS actual_rows, 3 AS expected_rows,
       IF(COUNT(*) = 3
          AND COUNT(CASE WHEN article_id = 900001 AND ROW_START BETWEEN @a_write_window_start AND @a_write_window_end
                         THEN 1 END) = 3
          AND COUNT(CASE WHEN revision_id = 910001 AND source_revision_utc = '2020-01-01'
                         AND BINARY content = 'Synthetic first revision' THEN 1 END) = 1
          AND COUNT(CASE WHEN revision_id = 910002 AND source_revision_utc = '2021-01-01'
                         AND BINARY content = 'Synthetic second revision' THEN 1 END) = 1
          AND COUNT(CASE WHEN revision_id = 910003 AND source_revision_utc = '2023-01-01'
                         AND BINARY content = 'Synthetic third revision' THEN 1 END) = 1,
          'PASS', 'FAIL') AS result
FROM temporal_import_time_demo FOR SYSTEM_TIME ALL;

SELECT MIN(CASE WHEN revision_id = 910001 THEN ROW_START END),
       MIN(CASE WHEN revision_id = 910002 THEN ROW_START END)
INTO @a_first_start, @a_second_start
FROM temporal_import_time_demo FOR SYSTEM_TIME ALL
WHERE article_id = 900001;

SET @a_before_first = TIMESTAMPADD(MICROSECOND, -1, @a_first_start);
SET @a_before_second = TIMESTAMPADD(MICROSECOND, -1, @a_second_start);
SET @a_after_second = TIMESTAMPADD(MICROSECOND, 1, @a_second_start);

WITH expected (case_id, verification, expected_rows, revision_id, content) AS (
    SELECT 1, 'A: before the first local write', 0, NULL, NULL
    UNION ALL SELECT 2, 'A: just before the second local write', 1, 910001, 'Synthetic first revision'
    UNION ALL SELECT 3, 'A: exactly at the second local write', 1, 910002, 'Synthetic second revision'
    UNION ALL SELECT 4, 'A: between the second and third local writes', 1, 910002, 'Synthetic second revision'
    UNION ALL SELECT 5, 'A: 2021 source date as local system time', 0, NULL, NULL
    UNION ALL SELECT 6, 'A: current local row', 1, 910003, 'Synthetic third revision'
), observed AS (
    SELECT 1 AS case_id, revision_id, content
    FROM temporal_import_time_demo FOR SYSTEM_TIME AS OF TIMESTAMP @a_before_first
    UNION ALL SELECT 2, revision_id, content
    FROM temporal_import_time_demo FOR SYSTEM_TIME AS OF TIMESTAMP @a_before_second
    UNION ALL SELECT 3, revision_id, content
    FROM temporal_import_time_demo FOR SYSTEM_TIME AS OF TIMESTAMP @a_second_start
    UNION ALL SELECT 4, revision_id, content
    FROM temporal_import_time_demo FOR SYSTEM_TIME AS OF TIMESTAMP @a_after_second
    UNION ALL SELECT 5, revision_id, content
    FROM temporal_import_time_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2021-06-01 00:00:00'
    UNION ALL SELECT 6, revision_id, content FROM temporal_import_time_demo
)
SELECT e.verification, COUNT(o.revision_id) AS actual_rows, e.expected_rows,
       IF(COUNT(o.revision_id) = e.expected_rows AND MAX(o.revision_id) <=> e.revision_id
          AND BINARY MAX(o.content) <=> BINARY e.content, 'PASS', 'FAIL') AS result
FROM expected AS e
LEFT JOIN observed AS o ON o.case_id = e.case_id
GROUP BY e.case_id, e.verification, e.expected_rows, e.revision_id, e.content
ORDER BY e.case_id;

SET SESSION time_zone = @a_test_time_zone;
