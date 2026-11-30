-- Milestone 4A. Synthetic data only. This setup does not reset existing tables.
CREATE DATABASE IF NOT EXISTS capstone_benchmark;

CREATE TABLE IF NOT EXISTS capstone_benchmark.storage_ordinary (
    row_id INT UNSIGNED PRIMARY KEY,
    bucket SMALLINT UNSIGNED NOT NULL,
    revision_no SMALLINT UNSIGNED NOT NULL,
    payload VARCHAR(2048) NOT NULL,
    KEY by_bucket (bucket)
) ENGINE = InnoDB ROW_FORMAT = DYNAMIC DEFAULT CHARSET = ascii COLLATE = ascii_bin
  COMMENT = 'constructor-capstone:4a:ordinary:v1';

CREATE TABLE IF NOT EXISTS capstone_benchmark.storage_versioned (
    row_id INT UNSIGNED PRIMARY KEY,
    bucket SMALLINT UNSIGNED NOT NULL,
    revision_no SMALLINT UNSIGNED NOT NULL,
    payload VARCHAR(2048) NOT NULL,
    KEY by_bucket (bucket)
) ENGINE = InnoDB ROW_FORMAT = DYNAMIC DEFAULT CHARSET = ascii COLLATE = ascii_bin
  COMMENT = 'constructor-capstone:4a:versioned:v1' WITH SYSTEM VERSIONING;

CREATE TABLE IF NOT EXISTS capstone_benchmark.storage_partitioned (
    row_id INT UNSIGNED PRIMARY KEY,
    bucket SMALLINT UNSIGNED NOT NULL,
    revision_no SMALLINT UNSIGNED NOT NULL,
    payload VARCHAR(2048) NOT NULL,
    KEY by_bucket (bucket)
) ENGINE = InnoDB ROW_FORMAT = DYNAMIC DEFAULT CHARSET = ascii COLLATE = ascii_bin
  COMMENT = 'constructor-capstone:4a:partitioned:v1' WITH SYSTEM VERSIONING
  PARTITION BY SYSTEM_TIME (
    PARTITION p_history HISTORY,
    PARTITION p_current CURRENT
  );
