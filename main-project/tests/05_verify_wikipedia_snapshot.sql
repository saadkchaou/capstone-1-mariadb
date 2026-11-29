-- Read-only checks for the original five Berlin revisions (page 3354).
-- SHA-256 digests were calculated from their verified UTF-8 wikitext.
USE capstone_main;

SELECT 'Berlin snapshot and local history count' AS verification,
       (SELECT COUNT(*) FROM wikipedia_revision FOR SYSTEM_TIME ALL WHERE page_id = 3354) AS history_rows,
       IF(COUNT(*) = 1
          AND MAX(title) = 'Berlin'
          AND MAX(schema_version) = 1
          AND MAX(coverage_start_utc) = '2026-11-18 16:12:32'
          AND MAX(coverage_end_utc) = '2026-11-29 16:42:30'
          AND MAX(retrieved_at_utc) >= '2026-11-29 16:42:30'
          AND (SELECT COUNT(*) FROM wikipedia_revision FOR SYSTEM_TIME ALL WHERE page_id = 3354) = 5,
          'PASS', 'FAIL') AS result
FROM wikipedia_snapshot WHERE page_id = 3354;

WITH expected (revision_id, expected_start, expected_end, content_sha256) AS (
    SELECT 1386445498, TIMESTAMP '2026-11-18 16:12:32', TIMESTAMP '2026-11-25 20:43:34',
        '7af8c5e3c1602b39264637b2fa576c8027c5e77bbbb27214832ad48f2168cf56'
    UNION ALL SELECT 1387871196, TIMESTAMP '2026-11-25 20:43:34', TIMESTAMP '2026-11-26 11:23:36',
        '1039f0200227a95749ab30d37a0b34951a26315472317aacf852274bc66ccc99'
    UNION ALL SELECT 1388037347, TIMESTAMP '2026-11-26 11:23:36', TIMESTAMP '2026-11-26 21:23:49',
        '37eb7dff476561568284933c80fc47fec3568e5db0d299b64d84a8eaed17c82f'
    UNION ALL SELECT 1388160880, TIMESTAMP '2026-11-26 21:23:49', TIMESTAMP '2026-11-28 22:37:13',
        '1c5c155bdb169e7662247ec272d83f23301a29ce15ec9d446ec5c346c947adbf'
    UNION ALL SELECT 1388584169, TIMESTAMP '2026-11-28 22:37:13', TIMESTAMP '2026-11-29 16:42:30',
        'be0d70b89f2f5f01545dbb502315c15ac4144c05b7ae02196fb151758c55a0a1'
)
SELECT e.revision_id, e.expected_start, e.expected_end,
       IF(r.revision_timestamp_utc = e.expected_start AND r.valid_from_utc = e.expected_start
          AND r.valid_to_utc = e.expected_end AND SHA2(r.content, 256) = e.content_sha256
          AND r.revision_url = CONCAT('https://en.wikipedia.org/w/index.php?oldid=', e.revision_id),
          'PASS', 'FAIL') AS result
FROM expected AS e
LEFT JOIN wikipedia_revision AS r ON r.page_id = 3354 AND r.revision_id = e.revision_id
ORDER BY e.expected_start;

WITH expected (case_id, verification, source_at, revision_id) AS (
    SELECT 1, 'Before the oldest known revision', TIMESTAMP '2026-11-18 16:12:31.999999', NULL
    UNION ALL SELECT 2, 'At the oldest revision', TIMESTAMP '2026-11-18 16:12:32', 1386445498
    UNION ALL SELECT 3, 'Just before a change', TIMESTAMP '2026-11-25 20:43:33.999999', 1386445498
    UNION ALL SELECT 4, 'Exactly at a change', TIMESTAMP '2026-11-25 20:43:34', 1387871196
    UNION ALL SELECT 5, 'Between two revisions', TIMESTAMP '2026-11-26 00:00:00', 1387871196
    UNION ALL SELECT 6, 'At the latest revision', TIMESTAMP '2026-11-28 22:37:13', 1388584169
    UNION ALL SELECT 7, 'Just before coverage ends', TIMESTAMP '2026-11-29 16:42:29.999999', 1388584169
    UNION ALL SELECT 8, 'At the exclusive coverage end', TIMESTAMP '2026-11-29 16:42:30', NULL
    UNION ALL SELECT 9, 'After the snapshot coverage', TIMESTAMP '2026-11-30 00:00:00', NULL
)
SELECT e.verification, e.source_at, e.revision_id AS expected_revision_id, r.revision_id AS actual_revision_id,
       IF(r.revision_id IS NULL, 'outside known coverage', 'found') AS coverage_status,
       IF(r.revision_id <=> e.revision_id, 'PASS', 'FAIL') AS result
FROM expected AS e
LEFT JOIN wikipedia_snapshot AS s ON s.page_id = 3354
LEFT JOIN wikipedia_revision AS r ON r.page_id = s.page_id
    AND s.coverage_start_utc <= e.source_at AND e.source_at < s.coverage_end_utc
    AND r.valid_from_utc <= e.source_at AND e.source_at < r.valid_to_utc
ORDER BY e.case_id;
