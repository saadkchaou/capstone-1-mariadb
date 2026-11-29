-- Experiment A. All revision IDs, dates, and text are synthetic.
CREATE DATABASE IF NOT EXISTS capstone_main;
USE capstone_main;

SET @a_previous_time_zone = @@SESSION.time_zone;
SET SESSION time_zone = '+00:00';

DROP TABLE IF EXISTS temporal_import_time_demo;
CREATE TABLE temporal_import_time_demo (
    article_id INT PRIMARY KEY,
    revision_id INT NOT NULL,
    source_revision_utc DATETIME(6) NOT NULL,
    content TEXT NOT NULL
) ENGINE = InnoDB WITH SYSTEM VERSIONING;

SET @a_write_window_start = NOW(6);
INSERT INTO temporal_import_time_demo (article_id, revision_id, source_revision_utc, content)
VALUES (900001, 910001, '2020-01-01 00:00:00', 'Synthetic first revision');

SET @a_after_first_write = NOW(6);
DO SLEEP(0.05);

UPDATE temporal_import_time_demo
SET revision_id = 910002, source_revision_utc = '2021-01-01 00:00:00',
    content = 'Synthetic second revision'
WHERE article_id = 900001;

DO SLEEP(0.05);

UPDATE temporal_import_time_demo
SET revision_id = 910003, source_revision_utc = '2023-01-01 00:00:00',
    content = 'Synthetic third revision'
WHERE article_id = 900001;
SET @a_write_window_end = NOW(6);

SELECT revision_id, source_revision_utc, content,
       ROW_START AS local_write_start_utc, ROW_END AS local_write_end_utc
FROM temporal_import_time_demo FOR SYSTEM_TIME ALL
ORDER BY ROW_START;

SELECT '2021 source date used as system time' AS lookup, revision_id, content
FROM temporal_import_time_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2021-06-01 00:00:00';

SELECT 'After first local write' AS lookup, revision_id, content
FROM temporal_import_time_demo FOR SYSTEM_TIME AS OF TIMESTAMP @a_after_first_write;

SET SESSION time_zone = @a_previous_time_zone;
