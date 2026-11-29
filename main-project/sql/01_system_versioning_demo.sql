-- Run the full script in one connection with autocommit enabled.
CREATE DATABASE IF NOT EXISTS capstone_main;
USE capstone_main;

-- Rerunning this demo replaces this table and its history.
DROP TABLE IF EXISTS article_history_demo;

CREATE TABLE article_history_demo (
    article_id INT PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    content TEXT NOT NULL
) ENGINE = InnoDB WITH SYSTEM VERSIONING;

INSERT INTO article_history_demo (article_id, title, content)
VALUES (1, 'Berlin', 'Berlin is the capital of Germany.');

SET @berlin_original_at = NOW(6);
DO SLEEP(2);

UPDATE article_history_demo
SET content = 'Berlin is the capital of Germany and one of its 16 states.'
WHERE article_id = 1;

-- Current version.
SELECT article_id, title, content
FROM article_history_demo;

-- Both versions, in system-time order. MariaDB provides ROW_START and ROW_END.
SELECT article_id, title, content, ROW_START, ROW_END
FROM article_history_demo FOR SYSTEM_TIME ALL
ORDER BY ROW_START;

-- Version visible at the timestamp saved before the update.
SELECT article_id, title, content
FROM article_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP @berlin_original_at;
