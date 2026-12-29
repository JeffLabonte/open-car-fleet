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

The dashboard currently presents the shell state and preserves the Django
route as the login fallback. Feature parity, deployment serving, and traffic
cutover require the later migration issues and their rollback gates.

## Accessibility baseline

The shell includes a keyboard-visible skip link, semantic landmarks, labelled
navigation and controls, focusable main content, responsive layout, and
explicit loading/error status regions. New routes must preserve these
behaviours and add focused tests for route-specific interactions.
