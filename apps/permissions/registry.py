"""Catalogue of permissions and the standard church roles.

This file is the source of truth; `sync_roles` mirrors it into the database after
every migrate (and via `manage.py sync_roles`). Future modules add their own
permission codenames here (e.g. "events.manage") without schema changes.
"""

PERMISSIONS = {
    "membership.view": "View the member list and membership details",
    "membership.manage": "Approve, reject, suspend and reinstate memberships",
    "members.administer": "Administer member records",
    "roles.assign": "Assign and remove church roles",
    "church.manage": "Edit the church profile and grant support access",
    "content.manage": "Manage spiritual content (future module)",
    "finance.manage": "Manage financial records (future module)",
    "events.manage": "Manage events (future module)",
    "projects.manage": "Manage church projects (future module)",
    "audit.view": "View this church's audit trail",
}

ROLES = {
    "pastor": {
        "name": "Bishop / Pastor",
        "description": "Spiritual head of the church with full church-level authority.",
        "permissions": list(PERMISSIONS),
    },
    "finance_officer": {
        "name": "Finance Officer",
        "description": "Handles financial records. No access to other administration.",
        "permissions": ["finance.manage"],
    },
    "it_admin": {
        "name": "IT Administrator",
        "description": "Runs memberships, roles and the church profile. No finance access.",
        "permissions": [
            "membership.view", "membership.manage", "members.administer",
            "roles.assign", "church.manage", "audit.view",
        ],
    },
    "content_manager": {
        "name": "Content Manager",
        "description": "Manages spiritual content and events.",
        "permissions": ["content.manage", "events.manage"],
    },
}

# What a time-limited platform support grant allows: read-only visibility.
SUPPORT_ACCESS_PERMISSIONS = frozenset({"membership.view", "audit.view"})
MAX_SUPPORT_ACCESS_HOURS = 72


def sync_roles(permission_model, role_model, using="default"):
    """Idempotently create/update permissions and roles. Accepts historical models too."""
    created = {}
    for codename, description in PERMISSIONS.items():
        created[codename], _ = permission_model.objects.using(using).update_or_create(
            codename=codename, defaults={"description": description}
        )
    for code, spec in ROLES.items():
        role, _ = role_model.objects.using(using).update_or_create(
            code=code, defaults={"name": spec["name"], "description": spec["description"]}
        )
        role.permissions.set([created[name] for name in spec["permissions"]])
