"""Active users and accounts: those with jobs (any state, any partition)."""

from typing import Set

from .resources import Resource


def active_users(force_update: bool = False) -> Set[str]:
    """Users that own at least one job known to slurmctld (any state)."""
    jobs = (Resource.cached_resource("jobs", force_update) or {}).get("jobs", [])
    return {j["user_name"] for j in jobs if j.get("user_name")}


def active_accounts(force_update: bool = False) -> Set[str]:
    """Accounts that have an association of an active user.

    shortcut: only the account of the association itself, not its parents;
    add them if tree views need the parents of active accounts.
    """
    users = active_users(force_update)
    assocs = (Resource.cached_resource("associations", force_update) or {}).get(
        "associations", []
    )
    return {a["account"] for a in assocs if a.get("user") in users and a.get("account")}
