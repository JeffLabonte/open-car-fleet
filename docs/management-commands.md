<!-- docs-review: 2026-12-29 -->

# Management commands

Project management commands run through `manage.py` at `src/manage.py` with Poetry:

```bash
poetry run python src/manage.py <command>
```

## import_csv

Import normalized CSV datasets into the database.

```bash
poetry run python ./src/manage.py import_csv Car src/imports/cars.csv --fleet <fleet-uuid>
poetry run python ./src/manage.py import_csv WorkJob src/imports/workjobs.csv --fleet <fleet-uuid>
poetry run python ./src/manage.py import_csv Report src/imports/reports_FMG3809.csv --fleet <fleet-uuid>
```

- The importer supports normalized UTF-8 CSV files for `Car`, `WorkJob`, and `Report`.
- Every command-line import requires `--fleet <fleet-uuid>`, which scopes imported records to the target fleet.
- Automatic dialect detection via Python's `csv.Sniffer` supports comma, semicolon, tab, or pipe delimited CSV files.
- Car imports use a single target fleet. In the web UI, use the fleet detail page and choose `Import cars`; in the CLI, pass `--fleet <fleet-uuid>`.
- Work jobs and reports are imported from the selected car page in the web UI. In that flow, the selected car is applied automatically, so the CSV file can omit `car`.
- In the CLI or any non-car-scoped flow, the `car` field can reference an existing car by UUID, VIN, license plate, or usual name.
- List fields such as `required_items`, `documents`, and `photos` accept newline-delimited strings in quoted CSV cells.

## export_fleet

Export one fleet to an Excel backup workbook.

```bash
poetry run python ./src/manage.py export_fleet <fleet-uuid>
poetry run python ./src/manage.py export_fleet <fleet-uuid> --output ./backups/my-fleet.xlsx
```

- Fleet backups are available from the fleet detail page (`Export to Excel`), from the fleet list quick action, and from the `export_fleet` management command.
- Export requires owner or manager role for the target fleet in the web UI.
- The default workbook includes `meta`, `fleet`, `memberships`, `cars_import`, `workjobs_import`, and `reports_import` sheets.
- The `*_import` sheets use the same column names as the CSV import schemas so they can be round-tripped through `import_csv` after extracting each sheet to a CSV file.
- Round-trip safety: a sheet exported from a multi-car fleet contains a `car` column with each row's vehicle reference. Importing such a sheet through the **car-scoped web import** applies every row to the selected car and ignores (or rejects) mismatched car references. To restore a multi-car sheet faithfully, extract it to CSV and run `import_csv WorkJob|Report <file> --fleet <fleet-uuid>` (or `import_csv Car <file> --fleet <fleet-uuid>` for cars), which honours each row's `car` reference. The car-scoped web flow is intended for single-vehicle sheets only.
- Dry-run (`--dry-run` or the web "Validate" path) validates records without writing, and is recommended as a preview before restoring.
- Records intentionally excluded from restore: invitations, car parts, inspections, car documents, fleet memberships, and the binary content of uploaded file attachments. External-link attachments are restored. Uploaded attachment file names are preserved in the `uploaded_attachments` column for reference but are not re-created (the importer reports that column as an ignored field).
- Invitation history is intentionally excluded from the default export.

## convert_user_to_mechanic

Promote an existing user to mechanic:

```bash
poetry run python src/manage.py convert_user_to_mechanic <email>
```

## worker and healthcheck_worker

The production worker runs the durable PostgreSQL-backed job loop:

```bash
poetry run python src/manage.py worker --list
poetry run python src/manage.py worker --once --max-jobs 20
poetry run python src/manage.py worker --retry-failed --once
poetry run python src/manage.py healthcheck_worker
```

`worker --poll-seconds 2` is the Compose default. Use `--once` for a bounded
operator action; do not run two ad-hoc workers against the same schedule
without an idempotency key. See the [worker contract](specifications/worker-api-contract.md)
and [worker operations](operations/worker.md).

## purge_staged_attachments

Remove unclaimed staged uploads after their retention window:

```bash
poetry run python src/manage.py purge_staged_attachments
```

Production schedules this through the running web image. It is safe to run
manually after confirming the target environment and current upload activity.

## send_test_email

Send a controlled test message without exposing credentials:

```bash
poetry run python src/manage.py send_test_email \
  --to <operator-address> \
  --from <verified-sender> \
  --backend <backend-path>
```

Use the local test backend unless delivery is explicitly being verified.
Never put a provider token in command arguments or paste delivery output into
public documentation.

## restore_db

`restore_db` is the container-level database/media recovery adapter. Production
recovery should use the coordinated
[backup and restore runbook](operations/backup-restore.md), which creates
safety snapshots and restores both persistent stores.

# CSV import schemas

Each import file contains a header row with field names, followed by data rows.

## Car import schema

Use this from a fleet page in the web UI or with `import_csv Car ... --fleet <fleet-uuid>` in the CLI.

Required fields:
- `make`: string
- `model`: string

Optional fields:
- `usual_name`: string
- `colour`: string
- `year`: integer
- `mileage`: integer
- `vin`: string, 11 to 17 chars, no `I`, `O`, or `Q`
- `license_plate`: string

Example:

```csv
usual_name,make,model,colour,year,mileage,vin,license_plate
Daily Driver,Toyota,Corolla,,2018,92450,2T1BURHE5JC512345,ABC 123
,Mazda,CX-5,,2021,,,
```

Notes:
- Do not include `fleet` in the CSV for the web flow. The selected fleet is applied by the UI.
- The CLI also ignores any `fleet` field in the CSV and uses `--fleet` instead.

## Work job import schema

Use this from a car page in the web UI or with `import_csv WorkJob ... --fleet <fleet-uuid>` in the CLI.

Required fields:
- `title`: string

Optional fields:
- `car`: string or UUID when the import is not already scoped to a selected car
- `maintenance_type`: string
- `assigned_to`: mechanic username, mechanic email, or user id
- `assigned_shop`: known shop name, known shop email, or shop id
- `planned_date`: `YYYY-MM-DD`, `YYYY-MM`, or `YYYY`
- `is_done`: boolean, or `true`/`false`-like string values
- `done_date`: `YYYY-MM-DD`, `YYYY-MM`, or `YYYY`
- `required_items`: newline-delimited string in quoted CSV cell
- `urgency`: `ahead` or `soon`
- `status`: `pending`, `in_progress`, `done`, or `cancelled`
- `notes`: string

Example for car-scoped web import:

```csv
title,maintenance_type,planned_date,required_items,urgency,status,notes
Oil change,Routine,2026-08-15,"5W-30 oil
Oil filter",soon,pending,Use OEM filter.
```

Example for CLI or non-car-scoped import:

```csv
car,title,planned_date,required_items
2T1BURHE5JC512345,Brake inspection,2026-09,"Brake cleaner
Shop towels"
```

Notes:
- `assigned_to` and `assigned_shop` are mutually exclusive.
- `assigned_to` must resolve to an existing mechanic user.

## Report import schema

Use this from a car page in the web UI or with `import_csv Report ... --fleet <fleet-uuid>` in the CLI.

Required fields:
- `job_name`: string
- `date_done`: `YYYY-MM-DD`, `YYYY-MM`, or `YYYY`

Optional fields:
- `car`: string or UUID when the import is not already scoped to a selected car
- `mileage`: integer
- `assigned_to`: mechanic username, mechanic email, or user id
- `assigned_shop`: known shop name, known shop email, or shop id
- `documents`: newline-delimited string in quoted CSV cell
- `photos`: newline-delimited string in quoted CSV cell
- `note`: string
- `additional_information`: string

Example for car-scoped web import:

```csv
job_name,date_done,mileage,documents,photos,note
Front brake service,2026-08-03,93120,invoice-2026-08-03.pdf,"before.jpg
after.jpg",Pads and rotors replaced.
```

Example for CLI or non-car-scoped import:

```csv
car,job_name,date_done,note
Daily Driver,Battery replacement,2026-07-01,Installed AGM battery.
```

Notes:
- `assigned_to` and `assigned_shop` are mutually exclusive.
- `assigned_to` must resolve to an existing mechanic user.

# Import behavior summary

- Unknown fields are ignored and reported as warnings.
- If any row has validation errors, the whole import is treated as invalid and nothing is written.
- `dry_run` validates records without saving them.
- In the web flow, fleet pages import cars only, and car pages import work jobs or reports only.
