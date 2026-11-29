-- Run after the demo in the same connection to reuse @berlin_original_at.
USE capstone_main;

SELECT
    'Current record' AS verification,
    COUNT(*) AS actual_rows,
    1 AS expected_rows,
    CASE
        WHEN COUNT(*) = 1
         AND COUNT(CASE WHEN article_id = 1 AND BINARY title = 'Berlin'
                         AND BINARY content = 'Berlin is the capital of Germany and one of its 16 states.'
                        THEN 1 END) = 1
        THEN 'PASS' ELSE 'FAIL'
    END AS result
FROM article_history_demo;

SELECT
    'All versions' AS verification,
    COUNT(*) AS actual_rows,
    2 AS expected_rows,
    CASE
        WHEN COUNT(*) = 2
         AND COUNT(CASE WHEN article_id = 1 AND BINARY title = 'Berlin'
                         AND BINARY content = 'Berlin is the capital of Germany.'
                        THEN 1 END) = 1
         AND COUNT(CASE WHEN article_id = 1 AND BINARY title = 'Berlin'
                         AND BINARY content = 'Berlin is the capital of Germany and one of its 16 states.'
                        THEN 1 END) = 1
        THEN 'PASS' ELSE 'FAIL'
    END AS result
FROM article_history_demo FOR SYSTEM_TIME ALL;

SELECT
    'Original record as of saved timestamp' AS verification,
    COUNT(*) AS actual_rows,
    1 AS expected_rows,
    CASE
        WHEN @berlin_original_at IS NOT NULL AND COUNT(*) = 1
         AND COUNT(CASE WHEN article_id = 1 AND BINARY title = 'Berlin'
                         AND BINARY content = 'Berlin is the capital of Germany.'
                        THEN 1 END) = 1
        THEN 'PASS' ELSE 'FAIL'
    END AS result
FROM article_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP @berlin_original_at;
