<!-- docs-review: 2026-12-29 -->

# Vehicle telemetry API v1

Status: active. The ingestion interface matches Android open-car-hud; changes
to these paths, request fields, status semantics or response shapes require
coordination with that client. The implementation extends ADR 0001's
FastAPI/shared-domain boundary.

## Device setup and authentication

Sign in to the web application using Hanko. Under **Profile → Device tokens**,
create a labelled token and copy it into open-car-hud immediately. It is shown
only in the creation response; neither the list nor the database retains its
plaintext. Revoke lost or unused devices from the same screen.

Every ingestion request requires:

```http
Authorization: Bearer ocfd_<token>
Content-Type: application/json
```

Tokens are bound to active users, not a particular car. They grant only
telemetry lookup/ingestion for cars that user can edit. Current fleet roles
are rechecked on each request. Device tokens do not grant general API access
or authenticate through Hanko. Browser token management uses Hanko and the
existing CSRF rules for cookie-authenticated writes.

The base is the frontend's trusted HTTPS origin plus `/api/v1/telemetry`.
For a deployment, append `/api/v1/telemetry` to the configured application
host.
This URL is a deployment target, not a claim that this release is live.

## Lookup

`GET /vehicles/{vin}`

VIN validation reuses `shop.validators.validate_vin`: uppercase, whitespace
removed, 11–17 alphanumerics excluding I, O and Q. An empty VIN is invalid.

```json
{"car_id":"e9c6011e-1fe8-4a18-9b11-e66d6f053f35","vin":"1HGCM82633A004352","usual_name":"Daily Driver"}
```

Only editable cars are usable for uploads. Unknown VINs and cars outside the
user's fleet access both return 404 `vin_not_found`. Visible but read-only
cars return 403 `forbidden`.

## Trip upsert

`PUT /trips/{client_trip_id}` with an app-generated UUID:

```json
{
  "vin":"1HGCM82633A004352",
  "started_at":"2026-12-28T14:00:00Z",
  "ended_at":"2026-12-28T14:30:00Z",
  "obd_distance_km":20.2,
  "gps_distance_km":20.4,
  "fuel_consumed_l":1.3
}
```

`vin` and `started_at` are required on each PUT. The other fields are optional.
Distance and fuel quantities must be finite and nonnegative. Start/end times
are ISO-8601 strings with a timezone, stored in UTC; no naive timestamps or
Unix numeric timestamps. If both are supplied, end cannot precede start.

Response (always 200 on success):

```json
{"trip_id":"33b6c699-5274-41dc-93d3-13b89566c39b","car_id":"e9c6011e-1fe8-4a18-9b11-e66d6f053f35"}
```

The server UUID is stable across retries. `client_trip_id` is globally unique,
and permanently bound to the original normalized VIN and car. A different
VIN returns 409 `vin_mismatch` without mutation. An inaccessible collision
returns 404 without revealing the existing VIN or trip.

Only explicitly supplied non-null fields update stored values. Omitted fields
and optional nulls never erase measurements; zero is a real measurement.
Concurrent retries preserve uniqueness and disjoint field updates. Supplied
values are not presumed to be monotonic counters.

A partial update whose new start conflicts with an existing end returns
retryable 409 `trip_state_conflict`; send a consistent complete timestamp pair.
This is not 422 because a later update can resolve it. Old/backlogged trips
are accepted. Existing trip uploads continue to use the original VIN if the
car's current VIN is edited; new-trip lookup uses the current VIN.

## Point batch

`POST /trips/{client_trip_id}/points`

```json
{
  "points":[{
    "seq":0,
    "recorded_at":"2026-12-28T14:00:01Z",
    "latitude":45.5,
    "longitude":-73.6,
    "accuracy_m":5,
    "altitude_m":25,
    "bearing_deg":120,
    "gps_speed_kmh":30,
    "obd_speed_kmh":31,
    "rpm":1500,
    "fuel_level_pct":75,
    "coolant_temp_c":85,
    "fuel_rate_lph":2.1
  }]
}
```

`points` is required, with zero to 500 points per batch. Each point requires:

| Field | Validity |
| --- | --- |
| seq | Integer, 0 through 9223372036854775807 |
| recorded_at | Timezone-aware ISO-8601 string, normalized to UTC |
| latitude | Finite number, -90 through 90 |
| longitude | Finite number, -180 through 180 |

Optional finite numeric fields:

| Field | Validity / units |
| --- | --- |
| accuracy_m | Nonnegative metres |
| altitude_m | Metres, including negative values |
| bearing_deg | 0 inclusive to 360 exclusive |
| gps_speed_kmh, obd_speed_kmh | Nonnegative km/h |
| rpm | Nonnegative engine revolutions/minute |
| fuel_level_pct | 0 through 100 |
| coolant_temp_c | Degrees Celsius, including negative values |
| fuel_rate_lph | Nonnegative litres/hour |

Omit unknown measurements. Optional nulls are accepted as unknown. Booleans,
numeric strings and non-finite numbers are not measurements. No speculative
RPM, speed, altitude, temperature or timestamp-age maximum is imposed.

Response:

```json
{"accepted":1,"duplicates":0}
```

Uniqueness is `(trip, seq)`, enforced by the database. The first persisted
point wins; retries never replace it. Duplicates within a request and against
stored points count as `duplicates`; `accepted + duplicates` equals the
submitted batch length. Empty batches return both counts as zero.
Counts remain exact under concurrent batches. Any invalid point rejects the
entire batch without writes. A missing trip returns retryable 404
`trip_not_found`; upsert the trip before retrying the points.

## Error and retry contract

Every error is JSON:

```json
{"error":{"code":"vin_not_found","message":"Vehicle not found."}}
```

| HTTP / code | Client behaviour |
| --- | --- |
| 401 invalid_authentication | Pause until device settings are saved again; token missing, invalid, revoked or inactive user |
| 403 forbidden | Pause; visible fleet/car no longer writable |
| 404 vin_not_found | Keep and retry; unknown or inaccessible VIN |
| 404 trip_not_found | Keep and retry; trip absent or inaccessible |
| 409 vin_mismatch | Discard trip; client ID already bound to a different VIN |
| 409 trip_state_conflict | Retry with consistent timestamps; does not trigger the VIN-mismatch discard rule |
| 422 validation_error | Discard malformed/permanently invalid trip or batch |
| 429 rate_limited | Back off; Retry-After header is supplied |
| 503 rate_limit_unavailable | Retry; protection fails closed on cache failure |
| 503 telemetry_unavailable | Retry; sanitized unexpected service failure |

An authenticated device gets 120 requests per 60-second fixed window,
independent of other devices behind the same NAT/proxy. Invalid authentication
attempts have a separate IP-based allowance of 120/minute. Shared Redis provides
cross-process enforcement in production; tests use the existing local cache.
Protected responses have `Cache-Control: no-store`.

## Web reads and privacy

The following are Hanko-only browser APIs, not Android ingestion routes:

- `GET|POST /api/v1/me/device-tokens`: list metadata / create a token.
  Creation returns metadata plus `token` once; listing never includes tokens
  or hashes.
- `DELETE /api/v1/me/device-tokens/{id}`: revoke the current user's token,
  returning 204. Other users' tokens return 404 `device_not_found`.
- `GET /api/v1/cars/{car_id}/trips?offset=0`: up to 50 newest trips,
  `items`, nullable `next_offset`, and `recorded_mileage_km`.
- `GET /api/v1/cars/{car_id}/trips/{trip_id}/points?after_seq=-1`:
  up to 500 points ordered by sequence, `items` and nullable `next_after_seq`.
  All recorded point measurements are available.

Reads are scoped to fleet membership, including viewers. The car page displays
paginated route segments, GPS/OBD speed series, distances and fuel. Recorded
car mileage is displayed separately: it is not an odometer baseline for a
historical or backlogged trip and is never automatically overwritten.

No external map requests occur by default. Enabling OpenStreetMap requests
tiles and reveals the viewed area/IP to that provider, with attribution and
an explicit notice. No external routing/geocoding receives the raw points.
Keep tiles within the OSM usage policy; do not prefetch or provide offline
tile downloads.

Trips/points are retained until the car is deleted; deletion cascades.
Revoking a device does not delete shared fleet history. Tokens, coordinates
and request bodies must not appear in server logs. Telemetry API access logging
is disabled in the gateway/runtime; unexpected errors are logged without
exception contents. Deployment preserves database backups, which may retain
deleted data under the operator's existing backup policy.
