"""Native accounting report field metadata and saved-inventory selection."""

import re

import click

from . import features
from .features import UnsupportedFeature

NEW_FIELDS = {
    "AvePids": "Average task/process count",
    "Billing": "Billing value",
    "BillingRaw": "Raw billing value",
    "Exclusive": "Exclusivity mode",
    "MaxPids": "Maximum task/process count",
    "MaxPidsNode": "Node recording the maximum process count",
    "MaxPidsTask": "Task recording the maximum process count",
    "OriginalSLUID": "Original Slurm unique job identifier",
    "OverSubscribe": "Resource sharing mode",
    "QOSREQ": "Requested QoS",
    "ReqReservation": "Requested reservation",
    "Restarts": "Job restart count",
    "SLUID": "Slurm unique job identifier",
    "SegmentSize": "Topology segment size",
    "SlurmRC": "Slurm return code",
}


def supported_fields():
    """Return only fields successfully inventoried for this client."""
    info = features.get_features()["tools"].get("sacct", {})
    return info.get("fields", []) if info.get("fields_status") == "ok" else []


def select_fields(value):
    """Require full supported field names; preserve native width modifiers."""
    available = {name.casefold(): name for name in supported_fields()}
    if not available:
        raise UnsupportedFeature(
            "sacct fields are unchecked or unavailable. Run slurm-cli recheck-features."
        )
    selected = []
    for part in value.split(","):
        match = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]*)(%-?[1-9][0-9]*)?", part.strip())
        if not match:
            raise click.BadParameter(
                "Use comma-separated field names with optional %WIDTH"
            )
        name = available.get(match[1].casefold())
        if name is None:
            raise UnsupportedFeature(
                f"Unsupported sacct field: {match[1]}. Run slurm-cli recheck-features."
            )
        selected.append(name + (match[2] or ""))
    return ",".join(selected)
