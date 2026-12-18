-- One-off, after deploying registry_docs. Companies opened in the app before the fix had their Companies House register row
-- (raw_data -> 'ds_companies_house') replaced by the API profile. This copies that profile into registry_docs, then removes the key
-- so the next monthly register import writes the register row back. Run the SELECT first to see how many rows it touches.
SET statement_timeout = 0;

SELECT count(*) AS rows_to_repair
FROM business_records
WHERE registration_number ~ '^[A-Z0-9]{8}$'
  AND raw_data::jsonb ? 'ds_companies_house'
  AND jsonb_typeof(raw_data::jsonb -> 'ds_companies_house') = 'object'
  AND NOT EXISTS (SELECT 1 FROM jsonb_object_keys(raw_data::jsonb -> 'ds_companies_house') k WHERE trim(k) = 'CompanyNumber');

BEGIN;

CREATE TEMP TABLE repair_rows ON COMMIT DROP AS
SELECT id, registration_number, raw_data::jsonb -> 'ds_companies_house' AS profile
FROM business_records
WHERE registration_number ~ '^[A-Z0-9]{8}$'
  AND raw_data::jsonb ? 'ds_companies_house'
  AND jsonb_typeof(raw_data::jsonb -> 'ds_companies_house') = 'object'
  AND NOT EXISTS (SELECT 1 FROM jsonb_object_keys(raw_data::jsonb -> 'ds_companies_house') k WHERE trim(k) = 'CompanyNumber');

INSERT INTO registry_docs (company_number, kind, payload, http_status, source_id, fetched_at)
SELECT registration_number, 'profile', profile::json, 200, 'ds_companies_house', now() FROM repair_rows
ON CONFLICT (company_number, kind) DO NOTHING;

UPDATE business_records b SET raw_data = (b.raw_data::jsonb - 'ds_companies_house')::json
FROM repair_rows r WHERE b.id = r.id;

COMMIT;
