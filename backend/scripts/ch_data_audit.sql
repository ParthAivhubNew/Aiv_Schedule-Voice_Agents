-- Read-only. Shows how much Companies House data the server holds. Takes a few minutes on the full table.
-- docker compose exec -T postgres psql -U <user> -d <db> < backend/scripts/ch_data_audit.sql
SET statement_timeout = 0;

SELECT
  count(*)                                                                AS companies,
  count(*) FILTER (WHERE lower(status) = 'active')                        AS active,
  count(*) FILTER (WHERE raw_data::jsonb ? 'ds_companies_house')          AS with_register_row,
  count(*) FILTER (WHERE officers IS NOT NULL)                            AS officers_saved,
  count(*) FILTER (WHERE people_checked_at IS NOT NULL)                   AS officers_checked,
  count(*) FILTER (WHERE significant_control IS NOT NULL)                 AS owners_saved,
  count(*) FILTER (WHERE owners_snapshot_on IS NOT NULL)                  AS owners_from_bulk_file,
  count(*) FILTER (WHERE employees IS NOT NULL)                           AS employee_figure,
  count(*) FILTER (WHERE COALESCE(NULLIF(raw_data::jsonb -> 'ds_companies_house' ->> 'Mortgages.NumMortCharges', ''),
                                  NULLIF(raw_data::jsonb -> 'ds_companies_house' ->> ' Mortgages.NumMortCharges', ''), '0') <> '0')
                                                                          AS has_any_charge
FROM business_records
WHERE confidence_tier = 'verified_registry';

SELECT key AS feed, value ->> 'status' AS status, value ->> 'last_run_at' AS last_run, value ->> 'last_event_at' AS last_event,
       value ->> 'coverage_pct' AS coverage_pct, value ->> 'snapshot' AS snapshot, value ->> 'error' AS error
FROM app_settings, jsonb_each(data::jsonb)
WHERE id = 'registry_feed_state'
ORDER BY key;

SELECT source, count(*) AS events, max(event_date) AS newest FROM registry_events GROUP BY source ORDER BY source;

-- Full API replies (after deploy): size per kind, then the whole table. Run after a ~1,000-company test run, with df -h, before a big run.
SELECT kind, count(*) AS rows, pg_size_pretty(avg(pg_column_size(payload))::bigint) AS avg_size,
       pg_size_pretty(sum(pg_column_size(payload))::bigint) AS total_size
FROM registry_docs GROUP BY kind ORDER BY kind;

SELECT pg_size_pretty(pg_total_relation_size('registry_docs')) AS registry_docs_on_disk;
