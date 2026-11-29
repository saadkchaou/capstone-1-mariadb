-- Run after Experiment C in the same connection with no open transaction.
USE capstone_main;
SET @c_test_time_zone = @@SESSION.time_zone;
SET @c_test_insert_history = @@SESSION.system_versioning_insert_history;
SET SESSION time_zone = '+00:00';

DELIMITER //
BEGIN NOT ATOMIC
    DECLARE overlap_rows INT;
    DECLARE overlap_matches INT;
    DECLARE duplicate_rows INT;
    DECLARE duplicate_matches INT;
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        SET SESSION system_versioning_insert_history = @c_test_insert_history;
        SET SESSION time_zone = @c_test_time_zone;
        RESIGNAL;
    END;

    IF @c_status = 'BLOCKED' THEN
        SELECT 'C: explicit history blocked by server or account' AS verification,
               @c_errno AS error_number, @c_sqlstate AS error_sqlstate, @c_message AS error_message,
               COUNT(*) AS actual_rows, 0 AS expected_rows,
               IF(COUNT(*) = 0, 'SKIP', 'FAIL') AS result
        FROM temporal_explicit_history_demo FOR SYSTEM_TIME ALL;
    ELSEIF @c_status = 'LOADED' THEN
        WITH expected (case_id, verification, expected_rows, revision_id, content) AS (
            SELECT 1, 'C: just before source coverage', 0, NULL, NULL
            UNION ALL SELECT 2, 'C: first source boundary', 1, 910001, 'Synthetic first revision'
            UNION ALL SELECT 3, 'C: just before the second source boundary', 1, 910001, 'Synthetic first revision'
            UNION ALL SELECT 4, 'C: second source boundary', 1, 910002, 'Synthetic second revision'
            UNION ALL SELECT 5, 'C: between the second and third source boundaries', 1, 910002, 'Synthetic second revision'
            UNION ALL SELECT 6, 'C: just before the third source boundary', 1, 910002, 'Synthetic second revision'
            UNION ALL SELECT 7, 'C: third source boundary', 1, 910003, 'Synthetic third revision'
            UNION ALL SELECT 8, 'C: exclusive end of source coverage', 0, NULL, NULL
            UNION ALL SELECT 9, 'C: current local query has no open system period', 0, NULL, NULL
        ), observed AS (
            SELECT 1 AS case_id, revision_id, content
            FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2019-12-31 23:59:59.999999'
            UNION ALL SELECT 2, revision_id, content
            FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2020-01-01 00:00:00'
            UNION ALL SELECT 3, revision_id, content
            FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2020-12-31 23:59:59.999999'
            UNION ALL SELECT 4, revision_id, content
            FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2021-01-01 00:00:00'
            UNION ALL SELECT 5, revision_id, content
            FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2022-06-01 00:00:00'
            UNION ALL SELECT 6, revision_id, content
            FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2022-12-31 23:59:59.999999'
            UNION ALL SELECT 7, revision_id, content
            FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2023-01-01 00:00:00'
            UNION ALL SELECT 8, revision_id, content
            FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2024-01-01 00:00:00'
            UNION ALL SELECT 9, revision_id, content FROM temporal_explicit_history_demo
        )
        SELECT e.verification, COUNT(o.revision_id) AS actual_rows, e.expected_rows,
               IF(COUNT(o.revision_id) = e.expected_rows AND MAX(o.revision_id) <=> e.revision_id
                  AND BINARY MAX(o.content) <=> BINARY e.content, 'PASS', 'FAIL') AS result
        FROM expected AS e
        LEFT JOIN observed AS o ON o.case_id = e.case_id
        GROUP BY e.case_id, e.verification, e.expected_rows, e.revision_id, e.content
        ORDER BY e.case_id;

        -- These inserts expose gaps in the keys of this alternative. Roll both back.
        SET SESSION system_versioning_insert_history = ON;
        START TRANSACTION;
        INSERT INTO temporal_explicit_history_demo
            (article_id, revision_id, content, source_from_utc, source_to_utc)
        VALUES
            (900001, 919001, 'Synthetic overlap probe', '2020-06-01', '2020-07-01'),
            (900001, 910001, 'Synthetic duplicate probe', '2024-01-01', '2025-01-01');

        SELECT COUNT(*),
               COUNT(CASE WHEN revision_id = 910001 AND BINARY content = 'Synthetic first revision' THEN 1 END)
               + COUNT(CASE WHEN revision_id = 919001 AND BINARY content = 'Synthetic overlap probe' THEN 1 END)
        INTO overlap_rows, overlap_matches
        FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2020-06-15 00:00:00'
        WHERE article_id = 900001;

        SELECT COUNT(*),
               COUNT(CASE WHEN BINARY content = 'Synthetic first revision' THEN 1 END)
               + COUNT(CASE WHEN BINARY content = 'Synthetic duplicate probe' THEN 1 END)
        INTO duplicate_rows, duplicate_matches
        FROM temporal_explicit_history_demo FOR SYSTEM_TIME ALL
        WHERE revision_id = 910001;

        ROLLBACK;
        SET SESSION system_versioning_insert_history = @c_test_insert_history;

        SELECT 'C: overlapping history can return ambiguous rows' AS verification,
               overlap_rows AS actual_rows, 2 AS expected_rows,
               IF(overlap_rows = 2 AND overlap_matches = 2, 'PASS', 'FAIL') AS result
        UNION ALL
        SELECT 'C: revision ID can repeat across system periods', duplicate_rows, 2,
               IF(duplicate_rows = 2 AND duplicate_matches = 2, 'PASS', 'FAIL');

        SELECT 'C: only the three original historical rows remain' AS verification,
               COUNT(*) AS actual_rows, 3 AS expected_rows,
               IF(COUNT(*) = 3 AND MIN(article_id) = 900001 AND MAX(article_id) = 900001
                  AND COUNT(CASE WHEN revision_id = 910001 AND BINARY content = 'Synthetic first revision'
                                 AND source_from_utc = '2020-01-01' AND source_to_utc = '2021-01-01' THEN 1 END) = 1
                  AND COUNT(CASE WHEN revision_id = 910002 AND BINARY content = 'Synthetic second revision'
                                 AND source_from_utc = '2021-01-01' AND source_to_utc = '2023-01-01' THEN 1 END) = 1
                  AND COUNT(CASE WHEN revision_id = 910003 AND BINARY content = 'Synthetic third revision'
                                 AND source_from_utc = '2023-01-01' AND source_to_utc = '2024-01-01' THEN 1 END) = 1,
                  'PASS', 'FAIL') AS result
        FROM temporal_explicit_history_demo FOR SYSTEM_TIME ALL;
    ELSE
        SELECT 'C: run the experiment first in this connection' AS verification, 'FAIL' AS result;
    END IF;
END//
DELIMITER ;

SET SESSION time_zone = @c_test_time_zone;
