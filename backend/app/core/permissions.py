"""Role → permission matrix. Enforced server-side by `app.core.deps` and module services."""

FARM_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "owner": {
        "farm.read", "farm.update", "farm.delete", "farm.members", "field.manage", "crop.manage",
        "case.create", "case.read", "irrigation.manage", "soil.manage", "task.manage", "task.read",
        "finance.read", "finance.manage", "weather.read",
    },
    "manager": {
        "farm.read", "farm.update", "farm.members", "field.manage", "crop.manage",
        "case.create", "case.read", "irrigation.manage", "soil.manage", "task.manage", "task.read",
        "finance.read", "finance.manage", "weather.read",
    },
    # Workers see their tasks and record field work, but not finances or billing.
    "worker": {"farm.read", "case.create", "case.read", "irrigation.manage", "task.read", "task.update_own", "weather.read"},
    "viewer": {"farm.read", "task.read", "weather.read"},
}

# Permissions an organisation role grants on farms that the farm owner has linked to that organisation.
ORG_ROLE_FARM_PERMISSIONS: dict[str, set[str]] = {
    "org_admin": {"farm.read", "case.read", "case.assign", "task.read", "task.manage", "weather.read", "finance.read"},
    "fpo_admin": {"farm.read", "case.read", "case.assign", "task.read", "task.manage", "weather.read"},
    "field_officer": {"farm.read", "case.read", "case.create", "task.read", "weather.read"},
    "member": set(),
}

ORG_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "org_admin": {"organisation.read", "organisation.manage_members", "organisation.update", "subscription.manage", "organisation.reports", "audit.read"},
    "fpo_admin": {"organisation.read", "organisation.manage_members", "organisation.reports"},
    "field_officer": {"organisation.read", "organisation.reports"},
    "member": {"organisation.read"},
}

PLATFORM_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "platform_admin": {
        "platform.user_admin", "platform.directory_admin", "platform.plan_admin", "platform.audit_read",
        "platform.case_oversight", "case.assign", "platform.model_admin", "platform.knowledge_admin",
        "platform.payments_admin", "platform.privacy_admin", "platform.metrics", "support.manage",
    },
    "support_agent": {"support.manage"},
    "expert": {"case.expert_review"},
}

PRIVILEGED_PLATFORM_ROLES = {"platform_admin", "support_agent"}
PRIVILEGED_ORG_ROLES = {"org_admin", "fpo_admin"}

FARM_ROLES = set(FARM_ROLE_PERMISSIONS)
ORG_ROLES = set(ORG_ROLE_PERMISSIONS)
PLATFORM_ROLES = set(PLATFORM_ROLE_PERMISSIONS)


def platform_permissions(roles: set[str]) -> set[str]:
    perms: set[str] = set()
    for r in roles:
        perms |= PLATFORM_ROLE_PERMISSIONS.get(r, set())
    return perms
