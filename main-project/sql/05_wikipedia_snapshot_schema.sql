-- Rerunnable setup for real Wikipedia data. Schema changes belong in migrations.
CREATE DATABASE IF NOT EXISTS capstone_main;
USE capstone_main;

CREATE TABLE IF NOT EXISTS wikipedia_snapshot (
    page_id BIGINT UNSIGNED PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    schema_version SMALLINT UNSIGNED NOT NULL,
    source_url VARCHAR(2048) CHARACTER SET ascii NOT NULL,
    retrieved_at_utc DATETIME(6) NOT NULL,
    coverage_start_utc DATETIME(6) NOT NULL,
    coverage_end_utc DATETIME(6) NOT NULL,
    UNIQUE KEY wikipedia_title (title),
    CONSTRAINT wikipedia_coverage_order CHECK (
        coverage_start_utc < coverage_end_utc AND coverage_end_utc <= retrieved_at_utc
    )
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_bin;

CREATE TABLE IF NOT EXISTS wikipedia_revision (
    revision_id BIGINT UNSIGNED PRIMARY KEY,
    page_id BIGINT UNSIGNED NOT NULL,
    revision_timestamp_utc DATETIME(6) NOT NULL,
    content LONGTEXT NOT NULL,
    revision_url VARCHAR(255) CHARACTER SET ascii NOT NULL,
    valid_from_utc DATETIME(6) NOT NULL,
    valid_to_utc DATETIME(6) NOT NULL,
    PERIOD FOR wikipedia_time (valid_from_utc, valid_to_utc),
    UNIQUE KEY wikipedia_validity_per_page (page_id, wikipedia_time WITHOUT OVERLAPS),
    CONSTRAINT wikipedia_revision_snapshot FOREIGN KEY (page_id) REFERENCES wikipedia_snapshot (page_id),
    CONSTRAINT wikipedia_validity_start CHECK (valid_from_utc = revision_timestamp_utc)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_bin WITH SYSTEM VERSIONING;
