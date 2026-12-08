-- Errors 26 and 28: remove the "FSB Admin" test entries (the seven "Wrote ... by FSB Admin" on & HALT LIMITED and the other stray ones)
-- from the FSB workspace. Run on the server:
--   docker exec -i aivhub_postgres psql -U postgres -d <database> -f - < clean_territory_test_entries.sql
-- Step 1 only lists rows. Step 2 hides them (deleted_at, the way the app deletes: the row stays for the audit trail). Run step 2 after
-- you have read step 1.

-- STEP 1: what would go
SELECT b.name, a.kind, a.by_name, left(a.note, 40) AS note, a.at, a.id
FROM business_activities a JOIN business_records b ON b.id = a.business_id
WHERE a.org_id = 'org_fsb_demo' AND a.by_name = 'FSB Admin' AND a.deleted_at IS NULL
ORDER BY b.name, a.at;

-- Entries on Apollo's Path Ltd (#28): listed for you to check, not removed here.
SELECT a.kind, a.by_name, left(a.note, 60) AS note, a.at, a.id
FROM business_activities a JOIN business_records b ON b.id = a.business_id
WHERE a.org_id = 'org_fsb_demo' AND b.name ILIKE 'Apollo%Path%' AND a.deleted_at IS NULL ORDER BY a.at;

-- STEP 2: hide the FSB Admin entries (uncomment, then run)
-- UPDATE business_activities SET deleted_at = now()
-- WHERE org_id = 'org_fsb_demo' AND by_name = 'FSB Admin' AND deleted_at IS NULL;
