-- Run after Experiment B in the same connection with no open transaction.
USE capstone_main;
SET @b_test_time_zone = @@SESSION.time_zone;
SET SESSION time_zone = '+00:00';

WITH expected (case_id, verification, source_at, expected_rows, revision_id, content) AS (
    SELECT 1, 'B: just before source coverage', TIMESTAMP '2019-12-31 23:59:59.999999', 0, NULL, NULL
    UNION ALL SELECT 2, 'B: first source boundary', TIMESTAMP '2020-01-01 00:00:00',
        1, 910001, 'Synthetic first revision'
    UNION ALL SELECT 3, 'B: just before the second source boundary', TIMESTAMP '2020-12-31 23:59:59.999999',
        1, 910001, 'Synthetic first revision'
    UNION ALL SELECT 4, 'B: second source boundary', TIMESTAMP '2021-01-01 00:00:00',
        1, 910002, 'Synthetic second revision (corrected local copy)'
    UNION ALL SELECT 5, 'B: between the second and third source boundaries', TIMESTAMP '2022-06-01 00:00:00',
        1, 910002, 'Synthetic second revision (corrected local copy)'
    UNION ALL SELECT 6, 'B: just before the third source boundary', TIMESTAMP '2022-12-31 23:59:59.999999',
        1, 910002, 'Synthetic second revision (corrected local copy)'
    UNION ALL SELECT 7, 'B: third source boundary', TIMESTAMP '2023-01-01 00:00:00',
        1, 910003, 'Synthetic third revision'
    UNION ALL SELECT 8, 'B: exclusive end of source coverage', TIMESTAMP '2024-01-01 00:00:00', 0, NULL, NULL
)
SELECT e.verification, COUNT(d.revision_id) AS actual_rows, e.expected_rows,
       IF(COUNT(d.revision_id) = e.expected_rows AND MAX(d.revision_id) <=> e.revision_id
          AND BINARY MAX(d.content) <=> BINARY e.content, 'PASS', 'FAIL') AS result
FROM expected AS e
LEFT JOIN temporal_bitemporal_demo AS d
    ON d.article_id = 900001 AND d.valid_from_utc <= e.source_at AND e.source_at < d.valid_to_utc
GROUP BY e.case_id, e.verification, e.expected_rows, e.revision_id, e.content
ORDER BY e.case_id;

SELECT 'B: earlier local copy for the same source date' AS verification,
       COUNT(*) AS actual_rows, 1 AS expected_rows,
       IF(COUNT(*) = 1 AND MAX(revision_id) = 910002
          AND BINARY MAX(content) = 'Synthetic second revision', 'PASS', 'FAIL') AS result
FROM temporal_bitemporal_demo FOR SYSTEM_TIME AS OF TIMESTAMP @b_before_correction
WHERE article_id = 900001 AND valid_from_utc <= @b_source_at AND @b_source_at < valid_to_utc;

SELECT 'B: 2021 source date as local system time' AS verification,
       COUNT(*) AS actual_rows, 0 AS expected_rows,
       IF(COUNT(*) = 0, 'PASS', 'FAIL') AS result
FROM temporal_bitemporal_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2021-06-01 00:00:00';

SELECT 'B: all four local versions include both copies of revision 910002' AS verification,
       COUNT(*) AS actual_rows, 4 AS expected_rows,
       IF(COUNT(*) = 4
          AND COUNT(CASE WHEN revision_id = 910002 AND BINARY content = 'Synthetic second revision'
                         THEN 1 END) = 1
          AND COUNT(CASE WHEN revision_id = 910002 AND BINARY content = 'Synthetic second revision (corrected local copy)'
                         THEN 1 END) = 1, 'PASS', 'FAIL') AS result
FROM temporal_bitemporal_demo FOR SYSTEM_TIME ALL;

DELIMITER //
BEGIN NOT ATOMIC
    DECLARE overlap_rejected BOOLEAN DEFAULT FALSE;
    DECLARE duplicate_rejected BOOLEAN DEFAULT FALSE;
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    BEGIN
        DECLARE CONTINUE HANDLER FOR 1062 SET overlap_rejected = TRUE;
        -- Fresh ID, overlapping source interval for the same article.
        INSERT INTO temporal_bitemporal_demo (article_id, revision_id, content, valid_from_utc, valid_to_utc)
        VALUES (900001, 919001, 'Synthetic overlap probe', '2020-06-01', '2020-07-01');
    END;
    BEGIN
        DECLARE CONTINUE HANDLER FOR 1062 SET duplicate_rejected = TRUE;
        -- Existing ID, outside the original source coverage.
        INSERT INTO temporal_bitemporal_demo (article_id, revision_id, content, valid_from_utc, valid_to_utc)
        VALUES (900001, 910001, 'Synthetic duplicate probe', '2024-01-01', '2025-01-01');
    END;
    ROLLBACK;

    SELECT 'B: overlapping source interval rejected' AS verification,
           IF(overlap_rejected, 'PASS', 'FAIL') AS result
    UNION ALL
    SELECT 'B: duplicate revision ID rejected', IF(duplicate_rejected, 'PASS', 'FAIL');
END//
DELIMITER ;

SET SESSION time_zone = @b_test_time_zone;
