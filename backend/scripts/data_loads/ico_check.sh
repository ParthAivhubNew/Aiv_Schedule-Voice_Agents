#!/usr/bin/env bash
# Is the ICO register of data controllers already held in business_records? Read-only.
# Usage: bash ico_check.sh [/path/to/register-of-data-controllers.csv]
#   no file  -> counts what the server holds (ICO- numbers, ds_ico source)
#   with file -> also says how many of the file's registration numbers are held and how many are missing
PG="docker exec -i aivhub_postgres psql -U ${POSTGRES_USER:-postgres} -d ${POSTGRES_DB:-aivhub}"
echo "=== Held on the server ==="
$PG -c "SELECT count(*) AS all_records,
  count(*) FILTER (WHERE registration_number LIKE 'ICO-%') AS with_ico_number,
  count(*) FILTER (WHERE sources::text LIKE '%ds_ico%') AS from_ico_source
  FROM business_records;"
$PG -c "SELECT id, status, records_found, records_new, records_updated, finished_at FROM data_source_runs WHERE source_id='ds_ico' ORDER BY started_at DESC LIMIT 3;" 2>&1
CSV="$1"
[ -z "$CSV" ] && exit 0
echo "=== Compare with $CSV ==="
{
  echo "CREATE TEMP TABLE f(n text);"
  echo "COPY f FROM STDIN;"
  python3 -c "
import csv,sys
r=csv.reader(open(sys.argv[1],newline='',encoding='utf-8-sig'));next(r)
for row in r:
    if row and row[0]: print('ICO-'+row[0].strip())
" "$CSV"
  echo '\.'
  echo "SELECT count(*) AS in_file, count(b.registration_number) AS held, count(*)-count(b.registration_number) AS missing
        FROM f LEFT JOIN (SELECT DISTINCT registration_number FROM business_records WHERE registration_number LIKE 'ICO-%') b ON b.registration_number=f.n;"
} | $PG
