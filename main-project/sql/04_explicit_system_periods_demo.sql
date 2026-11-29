-- Experiment C. All revision IDs, dates, and text are synthetic.
CREATE DATABASE IF NOT EXISTS capstone_main;
USE capstone_main;

SET @c_previous_time_zone = @@SESSION.time_zone;
SET @c_previous_insert_history = @@SESSION.system_versioning_insert_history;
SET @c_status = 'NOT RUN', @c_errno = NULL, @c_sqlstate = NULL, @c_message = NULL;
SET SESSION time_zone = '+00:00';

DROP TABLE IF EXISTS temporal_explicit_history_demo;
CREATE TABLE temporal_explicit_history_demo (
    article_id INT PRIMARY KEY,
    revision_id INT NOT NULL,
    content TEXT NOT NULL,
    source_from_utc TIMESTAMP(6) GENERATED ALWAYS AS ROW START,
    source_to_utc TIMESTAMP(6) GENERATED ALWAYS AS ROW END,
    PERIOD FOR SYSTEM_TIME (source_from_utc, source_to_utc),
    UNIQUE KEY revision_id_in_version (revision_id)
) ENGINE = InnoDB WITH SYSTEM VERSIONING;

DELIMITER //
BEGIN NOT ATOMIC
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        GET DIAGNOSTICS CONDITION 1
            @c_errno = MYSQL_ERRNO, @c_sqlstate = RETURNED_SQLSTATE, @c_message = MESSAGE_TEXT;
        SET SESSION system_versioning_insert_history = @c_previous_insert_history;
        SET SESSION time_zone = @c_previous_time_zone;
        IF @c_errno IN (1142, 1227, 1290) THEN
            SET @c_status = 'BLOCKED';
        ELSE
            RESIGNAL;
        END IF;
    END;

    SET SESSION system_versioning_insert_history = ON;
    INSERT INTO temporal_explicit_history_demo
        (article_id, revision_id, content, source_from_utc, source_to_utc)
    VALUES
        (900001, 910001, 'Synthetic first revision',  '2020-01-01', '2021-01-01'),
        (900001, 910002, 'Synthetic second revision', '2021-01-01', '2023-01-01'),
        (900001, 910003, 'Synthetic third revision',  '2023-01-01', '2024-01-01');
    SET SESSION system_versioning_insert_history = @c_previous_insert_history;
    SET @c_status = 'LOADED';
END//
DELIMITER ;

SELECT @@GLOBAL.secure_timestamp AS secure_timestamp, @c_status AS load_status,
       @c_errno AS error_number, @c_sqlstate AS error_sqlstate, @c_message AS error_message;

SELECT revision_id, content, source_from_utc, source_to_utc
FROM temporal_explicit_history_demo FOR SYSTEM_TIME ALL
ORDER BY source_from_utc;

SELECT revision_id, content
FROM temporal_explicit_history_demo FOR SYSTEM_TIME AS OF TIMESTAMP '2021-06-01 00:00:00'
WHERE article_id = 900001;

SET SESSION time_zone = @c_previous_time_zone;
