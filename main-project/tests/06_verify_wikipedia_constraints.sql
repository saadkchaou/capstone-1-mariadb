-- Run after verifying the original Berlin snapshot. Start with no open transaction.
-- Probe rows are synthetic and rolled back, even when a constraint unexpectedly allows a write.
USE capstone_main;

DELIMITER //
BEGIN NOT ATOMIC
    DECLARE probe_page BIGINT UNSIGNED DEFAULT 18446744073709551615;
    DECLARE probe_revision BIGINT UNSIGNED DEFAULT 18446744073709551615;
    DECLARE overlap_rejected BOOLEAN DEFAULT FALSE;
    DECLARE duplicate_rejected BOOLEAN DEFAULT FALSE;
    DECLARE first_revision_written BOOLEAN DEFAULT FALSE;
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    IF NOT EXISTS (SELECT 1 FROM wikipedia_revision WHERE page_id = 3354 AND revision_id = 1388584169)
       OR EXISTS (SELECT 1 FROM wikipedia_snapshot WHERE page_id = probe_page)
       OR EXISTS (SELECT 1 FROM wikipedia_revision FOR SYSTEM_TIME ALL WHERE revision_id = probe_revision) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Load the original Berlin snapshot and ensure the reserved probe IDs are unused.';
    END IF;

    START TRANSACTION;
    BEGIN
        DECLARE CONTINUE HANDLER FOR 1062 SET overlap_rejected = TRUE;
        INSERT INTO wikipedia_revision
            (revision_id, page_id, revision_timestamp_utc, content, revision_url, valid_from_utc, valid_to_utc)
        VALUES (probe_revision, 3354, '2026-11-19', 'Synthetic overlap probe', 'https://example.invalid',
                '2026-11-19', '2026-11-20');
    END;
    ROLLBACK;

    START TRANSACTION;
    INSERT INTO wikipedia_snapshot
        (page_id, title, schema_version, source_url, retrieved_at_utc, coverage_start_utc, coverage_end_utc)
    VALUES (probe_page, 'Synthetic rollback probe', 1, 'https://example.invalid', '2026-03-01', '2026-01-01', '2026-03-01');
    INSERT INTO wikipedia_revision
        (revision_id, page_id, revision_timestamp_utc, content, revision_url, valid_from_utc, valid_to_utc)
    VALUES (probe_revision, probe_page, '2026-01-01', 'Synthetic first write', 'https://example.invalid',
            '2026-01-01', '2026-02-01');
    SET first_revision_written = EXISTS (
        SELECT 1 FROM wikipedia_revision
        WHERE revision_id = probe_revision AND page_id = probe_page AND BINARY content = 'Synthetic first write'
    );
    BEGIN
        DECLARE CONTINUE HANDLER FOR 1062 SET duplicate_rejected = TRUE;
        INSERT INTO wikipedia_revision
            (revision_id, page_id, revision_timestamp_utc, content, revision_url, valid_from_utc, valid_to_utc)
        VALUES (1388584169, probe_page, '2026-02-01', 'Synthetic duplicate ID', 'https://example.invalid',
                '2026-02-01', '2026-03-01');
    END;
    ROLLBACK;

    SELECT 'Overlap with a different revision ID rejected' AS verification,
           IF(overlap_rejected, 'PASS', 'FAIL') AS result
    UNION ALL SELECT 'Duplicate revision ID on another page rejected', IF(duplicate_rejected, 'PASS', 'FAIL')
    UNION ALL SELECT 'Rollback removed the snapshot and its successful first revision',
        IF(first_revision_written AND duplicate_rejected
           AND NOT EXISTS (SELECT 1 FROM wikipedia_snapshot WHERE page_id = probe_page)
           AND NOT EXISTS (SELECT 1 FROM wikipedia_revision FOR SYSTEM_TIME ALL WHERE revision_id = probe_revision),
           'PASS', 'FAIL');
END//
DELIMITER ;
