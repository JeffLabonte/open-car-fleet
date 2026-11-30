# Authenticated main navigation

Status: active

This specification describes the primary navigation shown to authenticated
users and the visibility rule for inspection navigation.

## Destinations

The desktop sidebar and mobile tab bar must expose these primary destinations
in this order:

1. Dashboard — `/`
2. Inspections — `/inspections/`, only for mechanics
3. Other Shops — `/shops/`

The Cars list is not a primary navigation destination. Car routes remain
available from fleet and car detail workflows and their existing URLs and
authorization behavior are unchanged.

Mechanics also see a separate fleet workspace section below the account
controls. It provides fleet switching among the fleets they belong to and a
Create fleet action. Non-mechanics must not see this section or either action.

## Non-mechanics

Users whose `ShopUser.is_mechanic` is false must not see an Inspections item in
either responsive navigation variant. This is a presentation rule in addition
to the existing server-side authorization behavior; hiding the link must not
be treated as permission to access inspection endpoints.

## Synchronization convention

Treat this document as the reviewable contract for the authenticated main
navigation. When changing navigation destinations, labels, ordering, or the
mechanic-only visibility rule, update this document and the focused navigation
regression tests in the same change.
