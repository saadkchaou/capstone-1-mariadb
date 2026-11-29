-- Experiment B. All revision IDs, dates, and text are synthetic.
CREATE DATABASE IF NOT EXISTS capstone_main;
USE capstone_main;

SET @b_previous_time_zone = @@SESSION.time_zone;
SET SESSION time_zone = '+00:00';

DROP TABLE IF EXISTS temporal_bitemporal_demo;
CREATE TABLE temporal_bitemporal_demo (
    article_id INT NOT NULL,
    revision_id INT PRIMARY KEY,
    content TEXT NOT NULL,
    valid_from_utc DATETIME(6) NOT NULL,
    valid_to_utc DATETIME(6) NOT NULL,
    PERIOD FOR wikipedia_time (valid_from_utc, valid_to_utc),
    UNIQUE KEY one_source_revision_at_a_time (article_id, wikipedia_time WITHOUT OVERLAPS)
) ENGINE = InnoDB WITH SYSTEM VERSIONING;

-- The finite last end marks the end of known source coverage.
INSERT INTO temporal_bitemporal_demo
    (article_id, revision_id, content, valid_from_utc, valid_to_utc)
VALUES
    (900001, 910001, 'Synthetic first revision',  '2020-01-01', '2021-01-01'),
    (900001, 910002, 'Synthetic second revision', '2021-01-01', '2023-01-01'),
    (900001, 910003, 'Synthetic third revision',  '2023-01-01', '2024-01-01');

SET @b_before_correction = NOW(6);
DO SLEEP(0.05);

-- Correct the local copy of one revision without changing its source period.
UPDATE temporal_bitemporal_demo
SET content = 'Synthetic second revision (corrected local copy)'
WHERE revision_id = 910002;

SET @b_source_at = CAST('2021-06-01 00:00:00' AS DATETIME(6));

SELECT 'Current local copy for the source date' AS lookup, revision_id, content
FROM temporal_bitemporal_demo
WHERE article_id = 900001 AND valid_from_utc <= @b_source_at AND @b_source_at < valid_to_utc;

SELECT 'Earlier local copy for the same source date' AS lookup, revision_id, content
FROM temporal_bitemporal_demo FOR SYSTEM_TIME AS OF TIMESTAMP @b_before_correction
WHERE article_id = 900001 AND valid_from_utc <= @b_source_at AND @b_source_at < valid_to_utc;

SELECT revision_id, valid_from_utc, valid_to_utc, content,
       ROW_START AS local_write_start_utc, ROW_END AS local_write_end_utc
FROM temporal_bitemporal_demo FOR SYSTEM_TIME ALL
ORDER BY valid_from_utc, ROW_START;

SET SESSION time_zone = @b_previous_time_zone;
