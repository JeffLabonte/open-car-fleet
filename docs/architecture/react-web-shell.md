<!-- docs-review: 2026-12-29 -->

# React web shell

Issue [#169](https://github.com/JeffLabonte/open-car-fleet/issues/169) introduces
the first independently buildable React surface without switching production
traffic away from Django.

## Local workflow

From the repository root:

```bash
npm ci
npm run web:dev
npm run web:build
```

The development server serves `web/` and the production build is written to
`web/dist/`. The build is intentionally not committed; deployment integration
and route cutover remain separate migration slices.

## Boundaries

- `web/src/api.js` is the only API request helper. It sends same-origin
  credentials and converts non-success responses into an explicit `ApiError`.
- `web/src/main.jsx` owns routing, authentication loading/error states, and
  shared shell navigation.
- `web/src/i18n.js` provides the initial English Canadian and French Canadian
  strings. It does not capture user data.
- `web/src/theme.js` persists only the validated `light` or `dark` theme.
- The React app never accesses PostgreSQL, Redis, media, or Hanko directly.
  Authentication remains an API/Django boundary.

The dashboard now reads and writes fleets and cars through the versioned API.
Fleet and car forms remain beside the existing Django pages, which are
intentionally retained as the rollback path. Feature parity beyond these
resources, deployment serving, and traffic cutover require later migration
issues and their rollback gates.

The maintenance slice extends this boundary with fleet-scoped work jobs,
reports, inspections, and car documents. FastAPI delegates validation and
authorization to the existing Django forms, domain services, and fleet
permission helpers. Inspection drafts are persisted through the API and
autosaved by the React car page; finalization uses strict point validation.
Unified attachments are staged through FastAPI, claimed by the parent service,
and still served only by Django's permission-checked media view. Legacy Django
routes remain available for rollback and are not removed by this slice.

The authentication/profile slice keeps Hanko callback and logout semantics in
Django: React links to `/login/`, consumes the validated `/api/v1/me` identity,
and submits logout to Django with the CSRF token. FastAPI validates the same
Hanko session token for API access, rejects unsafe cookie-authenticated
requests without a matching CSRF header, and reuses the existing profile,
onboarding, and fleet permission services. Members, invitations, expiry, and
role changes are fleet-scoped; invitation acceptance still requires an
email match. Existing Django onboarding, profile, invitation, and maintenance
routes remain the rollback path.

## Accessibility baseline

The shell includes a keyboard-visible skip link, semantic landmarks, labelled
navigation and controls, focusable main content, responsive layout, and
explicit loading/error status regions. New routes must preserve these
behaviours and add focused tests for route-specific interactions.
