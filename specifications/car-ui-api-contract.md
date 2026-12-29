# Car UI/API Contract

Status: active

This specification describes the fleet-scoped car create/edit flow. Update this
file whenever the route, submitted fields, derived values, authorization
behavior, or persistence guarantees change.

## Fleet context

- Car creation is entered from a fleet context.
- The create route is:
  `GET|POST /fleets/{fleet_id}/cars/add/`
- `{fleet_id}` is the only source of fleet context for creation. The session
  and POST body must not select or override the fleet.
- The server must confirm that the authenticated user can edit the fleet before
  rendering or processing the form.
- Car editing is entered from:
  `GET|POST /cars/{car_id}/edit/`
- An edit always remains in the car's existing fleet. Fleet reassignment is
  unsupported.

## Form contract

The create and edit forms may submit:

- `usual_name` (optional)
- `make`
- `model`
- `colour`
- `year`
- `vin`
- `license_plate`
- `mileage`

The forms must not render or accept `fleet` as an editable field. Extra
submitted `fleet` data cannot change the persisted fleet.

## Default usual name

If `usual_name` is blank or whitespace when a car is saved, persist:

```text
{model} {year} {license_plate}
```

Missing components are omitted and the remaining components are joined with
single spaces. An explicitly supplied non-blank usual name is preserved.

Examples:

| Model | Year | License plate | Persisted usual name |
| --- | --- | --- | --- |
| Civic | 2024 | ABC123 | Civic 2024 ABC123 |
| Civic | 2024 | *(blank)* | Civic 2024 |
| Civic | *(blank)* | ABC123 | Civic ABC123 |

## Immutability and failure behavior

- Application save paths reject an attempted change to `fleet_id`.
- The database rejects direct SQL and queryset updates that change `fleet_id`.
- A failed fleet change must not persist a partial car update.
- Fleet membership and edit permissions are checked before create/update.

## Response behavior

- Successful create redirects to the new car detail page.
- Successful edit redirects to the edited car detail page.
- Missing or inaccessible fleet context is rejected using the application’s
  standard not-found/permission behavior.

## Synchronization convention

Treat this document as the reviewable contract for the car flow. When changing
the implementation, update this file in the same change and add or revise a
focused regression test. When changing this file first, use its route,
field, authorization, default-name, and immutability sections to drive the
implementation and tests.

## React/API migration slice

The versioned API exposes this scoped flow beside the existing Django routes:

- `GET /api/v1/fleets` and `GET /api/v1/fleets/{fleet_id}` read visible fleets.
- `POST /api/v1/fleets` creates a fleet for a mechanic; `PATCH` requires an
  owner or admin.
- `GET /api/v1/fleets/{fleet_id}/cars` and `GET /api/v1/cars/{car_id}` read
  visible cars.
- `POST /api/v1/fleets/{fleet_id}/cars` and `PATCH /api/v1/cars/{car_id}`
  reuse `CarForm`, VIN/license validation, fleet immutability, and shared
  authorization.

The React shell uses these endpoints for dashboard, fleet, and car pages.
Existing Django routes remain active as the rollback path; API errors use the
`{"error": {"code": "...", "message": "..."}}` envelope.

## Maintenance and document migration slice

Car detail maintenance resources are available through the same authenticated,
fleet-scoped API:

- `GET|POST /api/v1/cars/{car_id}/work-jobs` and `PATCH
  /api/v1/work-jobs/{id}` reuse `WorkJobForm` and the shared domain service.
- `GET|POST /api/v1/cars/{car_id}/reports` and `PATCH
  /api/v1/reports/{id}` preserve assignment mutual exclusion and expose only
  permission-checked attachment metadata.
- `GET|POST /api/v1/cars/{car_id}/inspections`, `PATCH
  /api/v1/inspections/{id}`, `POST /api/v1/inspections/{id}/finalize`, and
  `DELETE` support draft autosave while finalized history remains immutable.
- `GET|POST /api/v1/cars/{car_id}/documents`, `PATCH|DELETE
  /api/v1/documents/{id}` reuse car-document authorization.
- `POST /api/v1/attachments/staged` applies the existing extension, MIME,
  magic-byte, per-file, and per-user staged quota checks. Files are claimed by
  an authorized parent; media continues to be served only by Django's
  permission-checked attachment route.

The React car page renders loading, error, and empty states for each resource,
offers localized maintenance/document forms, and autosaves inspection drafts.
The existing Django maintenance, inspection, attachment, and document routes
remain enabled as the rollback path.
