<!-- docs-review: 2026-12-29 -->

# Open Car Fleet

Open Car Fleet is an open-source Django application for automotive maintenance
management. It helps individuals and shared fleets organise vehicles, plan
maintenance work, and record completed service reports.

## Start here

| Goal | Guide |
| --- | --- |
| Set up a development environment | [Development guide](development.md) |
| Deploy the application | [Deployment](deployment.md) |
| Operate, back up, or restore production | [Operations runbooks](operations/backup-restore.md) |
| Run management commands | [Management commands](management-commands.md) |
| Understand security operations | [Security](security/secrets-management.md) |
| Troubleshoot the full stack | [Troubleshooting](operations/troubleshooting.md) |
| Review architectural decisions | [Architecture ADRs](adr/0001-react-fastapi-worker-modularization.md) |
| Understand the migration map | [Target architecture](architecture/target-architecture.md) |

## Project capabilities

- Manage fleets and memberships with role-based access.
- Track cars with identity and maintenance context.
- Plan and assign work jobs to mechanics or known shops.
- Record maintenance reports with dates, mileage, notes, and attachments.
- Import normalized CSV datasets and export fleet backups to Excel.

## Documentation maintenance

Documentation sources live in the repository under `docs/`. Pull requests
build this site in strict mode, validate links, and scan public content for
secrets or private infrastructure details. A scheduled audit checks freshness
and link health so operational instructions do not silently drift.

When a change affects user-visible behaviour, operations, security, deployment,
or developer workflow, update the relevant guide in the same pull request.

The [service ownership guide](architecture/service-ownership.md) links the
React/FastAPI/worker ADRs, [API contract](specifications/api-contracts.md),
[worker contract](specifications/worker-api-contract.md), and staged
cutover/deprecation policy.
