"""Permission matrix (HLD 9.5). One place; every route checks through `can()`. Proven by tests/test_permissions.py.

Roles:
  admin             configuration, users, jobs, spend caps. Does not decide content (separation of duties)
  marketing_owner   decides content; sees everything except lead contact details
  sales             leads including contact details
  executive         aggregates only
  delivery_support  time-boxed, audited access for the delivery team; read-only operations view
"""

MATRIX: dict[str, set[str]] = {
    "dashboard.view":     {"admin", "marketing_owner", "sales", "executive", "delivery_support"},
    "search.view":        {"admin", "marketing_owner", "executive", "delivery_support"},
    "seo.view":           {"admin", "marketing_owner", "executive", "delivery_support"},
    "seo.manage":         {"admin", "marketing_owner"},  # run audits, raise tickets, freeze; approval stays below
    "approvals.view":     {"admin", "marketing_owner", "delivery_support"},
    "approvals.decide":   {"marketing_owner"},
    "content.edit":       {"marketing_owner"},
    "leads.view":         {"marketing_owner", "sales"},
    "leads.contact":      {"sales"},
    "knowledge.view":     {"admin", "marketing_owner", "delivery_support"},
    "knowledge.manage":   {"admin", "marketing_owner"},
    "jobs.view":          {"admin", "delivery_support"},
    "jobs.replay":        {"admin"},
    "usage.view":         {"admin", "marketing_owner", "delivery_support"},
    "usage.manage":       {"admin"},
    "audit.view":         {"admin", "marketing_owner"},
    "users.manage":       {"admin"},
}


def can(role: str | None, permission: str) -> bool:
    if permission not in MATRIX:
        raise KeyError(f"unknown permission {permission}")
    return role in MATRIX[permission]
