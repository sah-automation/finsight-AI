# ADR-0016: Split the admin role into `company_admin` and `platform_admin`

## Status

Accepted

Amends the role list in [ADR-0003](0003-role-vocabulary.md).

## Context

One role, `system_admin`, has been serving two unrelated principals:

- the **first user of a company**, who manages users, settings and audit for
  their own company; and
- the **platform operator**, who runs onboarding from a local tool with their
  own credentials and must never be a member of a customer company.

Conflating them was tolerable while onboarding was a public endpoint, but it is
not once onboarding is reachable only from local tooling: the customer role
must not carry the power to create tenants, and the platform principal must not
be able to sign in to the customer app.

Two constraints make the naming decision expensive to revisit. First, the role
string is replicated in five places that must agree exactly: the `Role` enum in
`src/finsight/core/types/__init__.py`, `config/permissions.yaml`,
`config/schema.yaml` (`rbac.roles`), the `users.role` CHECK constraint in the
initial migration, and the Cognito groups in `infra/cdk/stacks/auth.py`.
Second, the application is live in production, so `'system_admin'` already
exists in Cognito groups and `users.role` rows.

The obvious conventional answer for the customer role, `tenant_admin`, was
rejected: `GLOSSARY.md` already fixes **Company** as this repo's word for the
tenant boundary, and introducing "tenant" in the one string that Cognito, the
database and the permission matrix all key off would create a second name for
one concept. `customer_admin` was rejected for implying a person outside the
company, when all four company roles are held by users of that company.

For the platform role, `platform_operator` was rejected because "operator" is
overloaded in this stack (AWS operator tooling, on-call), and `system_operator`
was rejected for reintroducing the `system_` prefix this split exists to
retire. The two roles differ by **scope** — platform versus company — not by
seniority of the same job, so `platform_admin` names the platform-scoped
administrator without pretending the customer role is a lesser one.

## Decision

- The `Role` enum in `core/types` contains **only the four customer-facing
  roles**:
  - `EXECUTIVE_LEADERSHIP = 'executive_leadership'`
  - `CORPORATE_FINANCE_PLANNERS = 'corporate_finance_planners'`
  - `AUDIT_COMPLIANCE = 'audit_compliance'`
  - `COMPANY_ADMIN = 'company_admin'`
- `COMPANY_ADMIN = 'company_admin'` is the exact string used in Cognito
  groups, `config/permissions.yaml`, `config/schema.yaml` and the
  `users.role` database constraint.
- `platform_admin` is the canonical name of the platform-scoped principal, but
  it is **not** a member of `Role`, **not** a Cognito group, and **not** a role
  the customer app can authorise. Nothing in `RequestContext.role` may hold it.
- No Python representation of the platform principal is created yet. The name
  is reserved in this ADR and in `GLOSSARY.md`; when the platform tool design
  (issue #430) and the audit actor marker (issue #431) need a type, it is a
  separate enum or actor type in the platform/audit module — never `Role`.
- `SYSTEM_ADMIN` is removed from the enum outright. No deprecated member and no
  enum-level alias are kept. If the production cutover needs a window in which a
  legacy `'system_admin'` claim or row is still present, the mapping lives at
  the authentication boundary (claim/row → `company_admin` when building
  `RequestContext`) and is removed with the migration; the enum always equals
  the target vocabulary.
- Renaming the customer role is not a new role: it is `system_admin` minus the
  platform powers, with no extra financial-content access.

## Consequences

- The enum, `config/permissions.yaml`, `config/schema.yaml`, the `users.role`
  CHECK constraint, the Cognito groups and the web auth mocks must move in one
  coordinated change; drift between any two of them is a security bug, not a
  type error.
- `PermissionsConfig.validate_permissions_complete` currently hardcodes
  `system_admin` (including the empty-category special case) and must be
  updated to `company_admin`.
- The role split does not decide what `company_admin` may do. The permission
  matrix (issue #427) must also resolve the pre-existing orphan action
  `view_documents`, which `permissions.yaml` grants to `system_admin` but which
  does not exist in the `Action` enum.
- Deployment ordering — Cognito group rename, database migration, and app
  deploy — is owned by the migration-strategy ticket (issue #429). The
  platform tool's authentication is owned by issue #428, and its design by
  issue #430.
- Removing the old string everywhere is tracked by issue #435.
