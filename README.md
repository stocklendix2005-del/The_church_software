# The Church Software (TCS) — Phase 1: Core Foundation

*Strengthen bond and spirituality.*

Phase 1 provides the secure base for every later module: custom user accounts, churches
(tenants), church membership with an approval workflow, church-level RBAC, strict tenant
isolation, and an append-only audit log. No financial, token, testimony, event or project
features exist yet (see "Remaining work").

## Stack and versions

| Component | Version | Notes |
|---|---|---|
| Python | 3.10 – 3.13 | Developed against 3.13. Django 5.2.8+ is needed for 3.14. |
| Django | 5.2 LTS | Uses `CheckConstraint(condition=…)` (Django 5.1+). |
| Django REST Framework | 3.16 | Session auth, read-only endpoints in Phase 1. |
| PostgreSQL | 14+ | Tested layout targets 16. |
| psycopg | 3.2 (binary) | |
| django-environ | 0.12 | Settings come from `.env` / environment. |

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Database (as the postgres superuser)
sudo -u postgres psql <<'SQL'
CREATE USER tcs_user WITH PASSWORD 'choose-a-password';
CREATE DATABASE tcs_database OWNER tcs_user;
ALTER USER tcs_user CREATEDB;   -- needed so `manage.py test` can create test_tcs_database
SQL

# 2. Environment
cp .env.example .env            # then edit SECRET_KEY and DATABASE_PASSWORD
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"

# 3. Schema (migrations are generated from the models, then applied)
python manage.py makemigrations accounts churches members permissions audit
python manage.py migrate        # also seeds permissions and the four standard roles

# 4. First accounts
python manage.py createsuperuser                    # platform Super Administrator
python manage.py bootstrap_church --church-name "Grace Chapel" --username pastor --email pastor@example.com
python manage.py runserver
```

`makemigrations` must be run once **before** the first `migrate` so the custom user model
is in the very first migration. Commit the generated `apps/*/migrations/0001_initial.py`.

Run the tests (97 test methods across `tests/`): `python manage.py test tests` (needs the `CREATEDB` privilege above).

### Useful URLs

| URL | Purpose |
|---|---|
| `/accounts/register/`, `/accounts/login/` | Registration (creates user + **pending** membership) and login |
| `/` | Authenticated landing; redirects to your church |
| `/c/<church-slug>/` | Member home (approved members of an active church only) |
| `/c/<church-slug>/membership/` | Your own membership status (pending / rejected / suspended page) |
| `/c/<church-slug>/admin/` | Church administration hub |
| `/c/<church-slug>/admin/members/` | Approve / reject / suspend / reinstate |
| `/c/<church-slug>/admin/roles/` | Assign and remove church roles |
| `/platform/churches/` | Super Administrator: activate / suspend / deactivate churches |
| `/api/v1/me/`, `/api/v1/churches/<slug>/members/` | DRF endpoints |
| `/platform-admin/` | Django admin (platform accounts and churches only) |

## Project layout

```
config/settings/{base,development,production}.py   environment-split settings
apps/accounts/      custom User, registration, login/logout, password reset
apps/churches/      Church model, tenant-scoping base class, status services, profile
apps/members/       Member model, membership workflow services, member list, DRF API
apps/permissions/   Permission, Role, ChurchRoleAssignment, SupportAccessGrant, checks, mixins
apps/audit/         immutable AuditLog and the single `record()` entry point
templates/ static/ tests/
```

## Account uniqueness policy

* **username**: unique globally and case-insensitively (database constraint on `Lower(username)`).
* **email** and **phone number**: deliberately **not** unique. Relatives often share both.
  Email is indexed. Verification flags (`email_verified`, `phone_verified`) exist for later phases.
* A user account and a church membership are separate records.

## Database relationships

```mermaid
erDiagram
    USER ||--o{ MEMBER : "has memberships"
    CHURCH ||--o{ MEMBER : "owns"
    USER ||--o{ MEMBER : "approved_by"
    CHURCH ||--o{ CHURCH_ROLE_ASSIGNMENT : "owns"
    USER ||--o{ CHURCH_ROLE_ASSIGNMENT : "holds"
    ROLE ||--o{ CHURCH_ROLE_ASSIGNMENT : "granted as"
    ROLE }o--o{ PERMISSION : "bundles"
    CHURCH ||--o{ SUPPORT_ACCESS_GRANT : "owns"
    USER ||--o{ SUPPORT_ACCESS_GRANT : "grantee / granted_by"
    USER ||--o{ AUDIT_LOG : "actor (nullable)"
    CHURCH ||--o{ AUDIT_LOG : "church (nullable)"
```

Key constraints (all enforced in PostgreSQL as well as in code):

| Table | Constraint |
|---|---|
| `members_member` | one membership per `(church, user)`; `member_number` unique per church when set; status in allowed set; APPROVED requires `approved_by` and `approved_at`; REJECTED/SUSPENDED require a reason |
| `churches_church` | unique non-empty `registration_number`; unique `slug`; status in allowed set |
| `permissions_churchroleassignment` | one row per `(church, user, role)` |
| `permissions_supportaccessgrant` | `expires_at > created_at` |
| `accounts_user` | unique `Lower(username)` |

All primary keys on tenant data are UUIDs. Every church-owned model inherits
`ChurchOwnedModel` (required `church` FK, `for_church()` queryset method), so future modules
(events, projects, ledgers) get tenancy by inheriting one class.

## Membership workflow

`register → PENDING → approve → APPROVED` (records approver, timestamp, issues a per-church
member number under a row lock) · `PENDING → reject → REJECTED` (reason required) ·
`APPROVED → suspend → SUSPENDED` (reason required) · `SUSPENDED → reinstate → APPROVED`.
Each operation runs in one transaction, re-checks the actor's permission **in that church**,
forbids acting on your own membership, and writes an audit record.

## Roles and permissions

Permissions are codenames (`membership.manage`, `finance.manage`, …) in
`apps/permissions/registry.py`, synced to the database after every migrate. Roles:

| Role | Permissions |
|---|---|
| Bishop / Pastor | all church-level permissions |
| Finance Officer | `finance.manage` only |
| IT Administrator | membership, member administration, role assignment, church profile, audit view |
| Content Manager | `content.manage`, `events.manage` |

Assignments are per church, so one user can hold different roles in different churches.
Rules: roles go only to approved members of that church; you cannot assign or remove a role
containing permissions you do not hold (no escalation); you cannot remove your own role.
Church permissions are only effective while the user's membership is APPROVED and the
church is ACTIVE.

## Tenant isolation

* The church is resolved **only** from the URL slug (`/c/<slug>/…`), never from GET/POST data.
* `ChurchContextMixin` authorises the user against that church before any view code runs;
  `ChurchPermissionRequiredMixin` fails closed if no permission is declared.
* Object lookups use `Model.objects.for_church(church)`, so another church's record ID yields 404.
* Services re-check permission against the object's own church (writes are validated too).
* Registration only offers ACTIVE churches; the church field cannot be switched afterwards.

## Super Administrator vs church data

`is_superuser` is a **platform** flag. It lets the user manage church status and Django admin
but grants **no** church permissions. Exceptional access requires a `SupportAccessGrant`
created by a church administrator holding `church.manage`: time-limited (max 72 h), revocable,
read-only (`membership.view`, `audit.view`), and every use is audited (`support_access.used`).
Member, role-assignment and audit data are not registered in Django admin.

## Audit log

`AuditLog` records actor, church, action, target type/id, timestamp, IP and metadata.
Writing goes through `apps.audit.services.record()`, which drops metadata keys containing
password/token/secret/email/phone/session/etc. Records cannot be updated or deleted: model
`save()`/`delete()` and queryset `update()`/`delete()` raise `ImmutableAuditError`. Failed
logins store only whether the username matched an account, not the typed text.

## Security settings

CSRF on all forms; Django's default PBKDF2 password hashing; 10-character minimum
password with Django validators; HttpOnly + SameSite=Lax session cookies; `X-Frame-Options: DENY`;
nosniff; same-origin referrer policy. `production.py` adds HTTPS redirect, secure cookies, HSTS,
WhiteNoise, SMTP email and stderr-only logging; `DEBUG` is forced off and `ALLOWED_HOSTS` is
required. Secrets only come from the environment. Custom 403/404/500/CSRF pages never show traces.

## Verification status — read this

In the environment where this phase was written, Django, psycopg and a running PostgreSQL were
**not installable** (no package-index access). Therefore:

* The code compiles (`python -m compileall`) and a static check confirmed that every URL name and
  template referenced exists.
* **Migrations have not been generated, the database has not been connected, and the test suite
  has NOT been run.** Do not treat the acceptance criteria as met until you run the steps in
  "Setup" and `python manage.py test tests` on a machine with network access, and fix anything
  that surfaces.

## Known limitations and remaining work

* Migrations must be generated and committed (see Setup); first run may reveal small fixes.
* No login rate limiting / lockout (add `django-axes` or similar before production).
* A logged-in user cannot yet request membership in a **second** church (the data model supports it).
* No workflow yet for moving a member to the DEACTIVATED status (the status exists in the model).
* Email/phone verification flows are not built (flags only).
* No MFA. Development prints emails to the console; production needs SMTP settings in `.env`.
* Support-access grants exist as audited services (`grant_support_access`, `revoke_support_access`) with no web UI yet.
* Phase 2+ (dashboard, content, events, projects, M-Pesa, TOKEN ledger, notifications, reports)
  is intentionally not started.
