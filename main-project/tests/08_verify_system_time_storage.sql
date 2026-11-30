-- In the same HeidiSQL connection, set @benchmark_as_of_utc to the first
-- committed_observations[].utc value from the JSON for these exact tables.
-- Use a DATETIME(6) literal without the trailing Z. This script reads only.
USE capstone_benchmark;
SET @benchmark_previous_time_zone = @@SESSION.time_zone;
SET SESSION time_zone = '+00:00';

SELECT VERSION() AS mariadb_version, @@GLOBAL.innodb_page_size AS innodb_page_size_bytes;
SHOW CREATE TABLE capstone_benchmark.storage_partitioned;

SELECT TABLE_NAME, DATA_LENGTH, INDEX_LENGTH, DATA_LENGTH + INDEX_LENGTH AS allocated_total_bytes
FROM INFORMATION_SCHEMA.TABLES
WHERE TABLE_SCHEMA = 'capstone_benchmark'
  AND TABLE_NAME IN ('storage_ordinary', 'storage_versioned', 'storage_partitioned')
ORDER BY TABLE_NAME;

SELECT PARTITION_NAME, PARTITION_METHOD, PARTITION_DESCRIPTION, TABLE_ROWS AS estimated_rows,
       DATA_LENGTH, INDEX_LENGTH, DATA_LENGTH + INDEX_LENGTH AS allocated_total_bytes
FROM INFORMATION_SCHEMA.PARTITIONS
WHERE TABLE_SCHEMA = 'capstone_benchmark' AND TABLE_NAME = 'storage_partitioned'
ORDER BY PARTITION_ORDINAL_POSITION;

SELECT 'ordinary current' AS row_set, COUNT(*) AS exact_rows
FROM capstone_benchmark.storage_ordinary
UNION ALL SELECT 'versioned current', COUNT(*) FROM capstone_benchmark.storage_versioned
UNION ALL SELECT 'versioned ALL', COUNT(*) FROM capstone_benchmark.storage_versioned FOR SYSTEM_TIME ALL
UNION ALL SELECT 'partitioned current', COUNT(*) FROM capstone_benchmark.storage_partitioned
UNION ALL SELECT 'partitioned ALL', COUNT(*) FROM capstone_benchmark.storage_partitioned FOR SYSTEM_TIME ALL
UNION ALL SELECT 'p_current', COUNT(*) FROM capstone_benchmark.storage_partitioned PARTITION (p_current)
UNION ALL SELECT 'p_history', COUNT(*) FROM capstone_benchmark.storage_partitioned PARTITION (p_history);

SELECT 'ordinary' AS storage_design, row_id, bucket, revision_no, SHA2(payload, 256) AS payload_sha256
FROM capstone_benchmark.storage_ordinary WHERE row_id = 1
UNION ALL
SELECT 'versioned', row_id, bucket, revision_no, SHA2(payload, 256)
FROM capstone_benchmark.storage_versioned WHERE row_id = 1
UNION ALL
SELECT 'partitioned', row_id, bucket, revision_no, SHA2(payload, 256)
FROM capstone_benchmark.storage_partitioned WHERE row_id = 1;

SELECT 'versioned' AS storage_design, row_id, revision_no, LEFT(payload, 16) AS payload_prefix,
       SHA2(payload, 256) AS payload_sha256, ROW_START, ROW_END
FROM capstone_benchmark.storage_versioned FOR SYSTEM_TIME ALL WHERE row_id = 1
UNION ALL
SELECT 'partitioned', row_id, revision_no, LEFT(payload, 16), SHA2(payload, 256), ROW_START, ROW_END
FROM capstone_benchmark.storage_partitioned FOR SYSTEM_TIME ALL WHERE row_id = 1
ORDER BY storage_design, revision_no;

SELECT @benchmark_as_of_utc AS captured_initial_utc,
       IF(@benchmark_as_of_utc IS NULL, 'Set the captured UTC instant from the JSON first.', 'Expected revision_no is 0.') AS instructions;

-- Use the value from the JSON before running these comparisons.
SELECT 'versioned' AS storage_design, row_id, revision_no, LEFT(payload, 16) AS payload_prefix,
       SHA2(payload, 256) AS payload_sha256
FROM capstone_benchmark.storage_versioned FOR SYSTEM_TIME AS OF TIMESTAMP @benchmark_as_of_utc
WHERE row_id = 1
UNION ALL
SELECT 'partitioned', row_id, revision_no, LEFT(payload, 16), SHA2(payload, 256)
FROM capstone_benchmark.storage_partitioned FOR SYSTEM_TIME AS OF TIMESTAMP @benchmark_as_of_utc
WHERE row_id = 1;

EXPLAIN PARTITIONS
SELECT row_id, payload FROM capstone_benchmark.storage_partitioned WHERE bucket = 1;

EXPLAIN PARTITIONS
SELECT row_id, payload FROM capstone_benchmark.storage_partitioned FOR SYSTEM_TIME ALL WHERE bucket = 1;

SET SESSION time_zone = @benchmark_previous_time_zone;
