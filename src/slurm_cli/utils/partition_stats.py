"""Partition statistics: nodes, jobs, users, accounts and resource usage."""

import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional

from rich.box import SIMPLE_HEAVY
from rich.table import Table

from .events import expand_node_ranges
from .profiles import column_title, format_rows
from .utils import console

NODE_GROUPS = ["idle", "mixed", "alloc", "drain", "down", "other"]
_DOWN = {"DOWN", "FUTURE", "POWERED_DOWN", "POWERING_DOWN"}
_DRAIN = {"DRAIN", "DRAINING", "DRAINED", "FAIL", "NOT_RESPONDING"}
_BASE = {"IDLE": "idle", "MIXED": "mixed", "ALLOCATED": "alloc"}


def _num(v: Any) -> int:
    """Slurm numbers are plain ints or {"set":..,"number":..}."""
    if isinstance(v, dict):
        v = v.get("number", 0) if v.get("set") else 0
    return int(v or 0)


def node_group(states: List[str]) -> str:
    s = {x.upper() for x in states}
    if s & _DOWN:
        return "down"
    if s & _DRAIN:
        return "drain"
    return next((g for k, g in _BASE.items() if k in s), "other")


def parse_gres(text: str) -> Dict[str, int]:
    """'gpu:a100:4(IDX:0-3),gpu:2' -> {'gpu': 6}; counts per gres name."""
    out: Dict[str, int] = defaultdict(int)
    for item in re.sub(r"\([^)]*\)", "", text or "").split(","):
        parts = item.strip().split(":")
        if parts[0] and parts[0] != "(null)" and parts[-1].isdigit():
            out[parts[0]] += int(parts[-1]) if len(parts) > 1 else 1
    return dict(out)


def parse_tres(text: str) -> Dict[str, int]:
    out = {}
    for item in (text or "").split(","):
        k, _, v = item.partition("=")
        m = re.match(r"\d+", v)
        if m:
            out[k] = int(m.group())
    return out


def _res() -> Dict[str, int]:
    return {"total": 0, "used": 0, "unavail": 0, "free": 0}


def _new_partition(info: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "state": info.get("State", "-"),
        "max_time": info.get("MaxTime", "-"),
        "nodes": {"total": 0, "groups": dict.fromkeys(NODE_GROUPS, 0)},
        "node_states": Counter(),
        "resources": defaultdict(_res),
        "jobs": {"running": 0, "pending": 0, "other": 0},
        "job_states": Counter(),
        "users": defaultdict(lambda: defaultdict(int)),
        "accounts": defaultdict(lambda: defaultdict(int)),
    }


def compute_stats(
    nodes: Dict[str, Dict[str, Any]],
    jobs: Iterable[Dict[str, Any]],
    partitions: Dict[str, Dict[str, Any]],
    only: Optional[List[str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Aggregate per partition. A node/job in several partitions counts in each."""
    stats = {p: _new_partition(i) for p, i in partitions.items()}

    def get(p: str) -> Dict[str, Any]:
        return stats.setdefault(p, _new_partition({}))

    for node in nodes.values():
        states = node.get("state") or []
        states = [states] if isinstance(states, str) else states
        group = node_group(states)
        total = {"cpu": _num(node.get("cpus")), "mem": _num(node.get("real_memory"))}
        used = {
            "cpu": _num(node.get("alloc_cpus")),
            "mem": _num(node.get("alloc_memory")),
        }
        gt, gu = parse_gres(node.get("gres")), parse_gres(node.get("gres_used"))
        for g, n in gt.items():
            total[g], used[g] = n, gu.get(g, 0)
        for pname in node.get("partitions") or []:
            p = get(pname)
            p["nodes"]["total"] += 1
            p["nodes"]["groups"][group] += 1
            p["node_states"]["+".join(states) or "UNKNOWN"] += 1
            for r, t in total.items():
                x = p["resources"][r]
                x["total"] += t
                x["used"] += used[r]
                # idle capacity of drained/down nodes can't be used
                x["unavail"] += (t - used[r]) if group in ("drain", "down") else 0

    for job in jobs:
        state = job.get("job_state") or ["UNKNOWN"]
        state = state if isinstance(state, str) else state[0]
        kind = {"RUNNING": "running", "PENDING": "pending"}.get(state, "other")
        tres = parse_tres(job.get("tres_alloc_str")) if kind == "running" else {}
        for pname in (job.get("partition") or "").split(","):
            if not pname:
                continue
            p = get(pname)
            p["jobs"][kind] += 1
            p["job_states"][state] += 1
            for who, key in (("users", "user_name"), ("accounts", "account")):
                row = p[who][job.get(key) or "?"]
                row[kind] += 1
                row["cpus"] += tres.get("cpu", 0)
                row["gpus"] += tres.get("gres/gpu", 0)

    for p in stats.values():
        for x in p["resources"].values():
            x["free"] = max(0, x["total"] - x["used"] - x["unavail"])
    if only:
        stats = {k: v for k, v in stats.items() if k in only}
    return stats


def _kind(job: Dict[str, Any]) -> str:
    state = job.get("job_state") or ["UNKNOWN"]
    state = state if isinstance(state, str) else state[0]
    return {"RUNNING": "running", "PENDING": "pending"}.get(state, "other")


def _bucket() -> Dict[str, Any]:
    b: Dict[str, Any] = dict.fromkeys(
        ("running", "pending", "other", "cpus_running", "cpus_pending",
         "gpus_running", "gpus_pending", "nodes_pending"), 0
    )  # fmt: skip
    b["_nodes"] = set()  # distinct nodes of running jobs, replaced by a count
    return b


def _add(b: Dict[str, Any], kind: str, job: Dict[str, Any]) -> None:
    b[kind] += 1
    if kind == "other":
        return
    tres = parse_tres(
        job.get("tres_alloc_str" if kind == "running" else "tres_req_str")
    )
    b[f"cpus_{kind}"] += tres.get("cpu", 0)
    b[f"gpus_{kind}"] += tres.get("gres/gpu", 0)
    if kind == "running":
        b["_nodes"] |= expand_node_ranges(job.get("nodes") or "")
    else:
        b["nodes_pending"] += tres.get("node") or _num(job.get("node_count"))


def user_stats(
    jobs: Iterable[Dict[str, Any]], only: Optional[List[str]] = None
) -> Dict[str, Dict[str, Any]]:
    """Per user: counters by state group, in total (each job once) and per partition."""
    users: Dict[str, Dict[str, Any]] = {}
    for job in jobs:
        parts = [p for p in (job.get("partition") or "").split(",") if p]
        if only:
            parts = [p for p in parts if p in only]
        if not parts:
            continue
        kind = _kind(job)
        u = users.setdefault(
            job.get("user_name") or "?", {"total": _bucket(), "partitions": {}}
        )
        _add(u["total"], kind, job)
        for p in parts:
            _add(u["partitions"].setdefault(p, _bucket()), kind, job)
    for u in users.values():
        for b in (u["total"], *u["partitions"].values()):
            b["nodes_running"] = len(b.pop("_nodes"))
    return users


def _bucket_fields(b: Dict[str, Any]) -> Dict[str, Any]:
    total = b["running"] + b["pending"] + b["other"]
    return {
        "jobs_running": b["running"],
        "jobs_pending": b["pending"],
        "jobs_other": b["other"],
        "jobs_total": total,
        "jobs": f"{b['running']}/{b['pending']}/{total}",
        "nodes_running": b["nodes_running"],
        "nodes_pending": b["nodes_pending"],
        "cpus_running": b["cpus_running"],
        "cpus_pending": b["cpus_pending"],
        "gpus_running": b["gpus_running"],
        "gpus_pending": b["gpus_pending"],
        "cpu_used": b["cpus_running"],
        "gpu_used": b["gpus_running"],
    }


def user_rows(
    users: Dict[str, Dict[str, Any]], by_partition: bool = False
) -> List[Dict[str, Any]]:
    """Flat rows: one per user, or per (partition, user) with by_partition.

    Without by_partition each partition name is also a field (run/pend/other).
    """
    rows = []
    for name, u in users.items():
        if by_partition:
            rows += [
                {"partition": p, "name": name, **_bucket_fields(b)}
                for p, b in u["partitions"].items()
            ]
            continue
        cells = {
            p: "/".join(str(c[k]) for k in ("running", "pending", "other"))
            for p, c in sorted(u["partitions"].items())
        }
        rows.append(
            {
                "name": name,
                **_bucket_fields(u["total"]),
                "partitions": " ".join(f"{p}:{c}" for p, c in cells.items()),
                **cells,
            }
        )
    key = (lambda r: (r["partition"], -r["jobs_running"], -r["jobs_pending"], r["name"])
           if by_partition else
           (-r["jobs_running"], -r["jobs_pending"], r["name"]))  # fmt: skip
    return sorted(rows, key=key)


def user_columns(rows: List[Dict[str, Any]]) -> List[str]:
    fixed = set(_bucket_fields(_bucket() | {"nodes_running": 0})) | {
        "name",
        "partitions",
    }
    return USER_COLUMNS + sorted({k for r in rows for k in r} - fixed)


def print_user_stats(
    rows: List[Dict[str, Any]],
    columns: List[str],
    template: Optional[str] = None,
    styles: Optional[Dict[str, str]] = None,
    zebra: bool = False,
    mode: Optional[str] = None,
    titles: Optional[Dict[str, str]] = None,
) -> None:
    """Table: one row per user; partition columns hold running/pending/other."""
    titles = USER_HEADERS if titles is None else titles
    if not rows:
        console.print("[yellow]No jobs found.[/yellow]")
        return
    if template:
        for line in format_rows(template, rows, header=mode, titles=titles):
            console.print(line)
        return
    t = Table(
        title="User statistics (partition columns: running/pending/other jobs)",
        box=SIMPLE_HEAVY,
        show_header=mode != "none",
        row_styles=["", "on rgb(30,40,60)"] if zebra else None,
    )
    for c in columns:
        t.add_column(
            _heading(c, mode or "full", titles),
            justify="left" if c in ("name", "partitions") else "right",
            no_wrap=True,
            style=(styles or {}).get(c, ""),
        )
    for r in rows:
        t.add_row(*(str(r.get(c, "-")) for c in columns))
    console.print(t)


def to_plain(stats: Dict[str, Any]) -> Any:
    """Convert defaultdicts/Counters so the result is JSON-serialisable."""
    if isinstance(stats, dict):
        return {k: to_plain(v) for k, v in stats.items()}
    return stats


GIB = 1024

FIELDS = {
    "name": "Partition name (user name with --by-user)",
    "state": "Partition state (UP/DOWN/...)",
    "max_time": "Partition time limit",
    "nodes": "Total nodes",
    "nodes_idle": "Idle nodes",
    "nodes_mixed": "Mixed nodes",
    "nodes_alloc": "Fully allocated nodes",
    "nodes_drain": "Draining/drained/failed nodes",
    "nodes_down": "Down/future/powered-down nodes",
    "nodes_other": "Nodes in other states",
    "cpu": "CPUs used/total",
    "cpu_used": "CPUs in use",
    "cpu_total": "CPUs total",
    "cpu_free": "CPUs free (excluding drained/down nodes)",
    "gpu": "GPUs used/total",
    "gpu_used": "GPUs in use",
    "gpu_total": "GPUs total",
    "gpu_free": "GPUs free (excluding drained/down nodes)",
    "mem": "Memory GiB used/total",
    "mem_used": "Memory GiB in use",
    "mem_total": "Memory GiB total",
    "mem_free": "Memory GiB free (excluding drained/down nodes)",
    "jobs_running": "Running jobs",
    "jobs_pending": "Pending jobs",
    "jobs_other": "Jobs in other states",
    "users_total": "Distinct users with jobs in the partition",
    "users_running": "Users with running jobs",
    "users_pending": "Users with pending jobs",
    "users_other": "Users with jobs in other states",
    "accounts_total": "Distinct accounts with jobs in the partition",
    "accounts_running": "Accounts with running jobs",
    "accounts_pending": "Accounts with pending jobs",
    "accounts_other": "Accounts with jobs in other states",
    # --by-user only (name, jobs_*, cpu_used and gpu_used also apply there;
    # there they count the user's jobs / running CPUs / running GPUs)
    "partition": "[--by-user] using it as a field gives one row per partition+user pair",
    "jobs": "[--by-user] jobs as running/pending/total",
    "jobs_total": "[--by-user] all jobs",
    "nodes_running": "[--by-user] distinct nodes used by running jobs",
    "nodes_pending": "[--by-user] nodes requested by pending jobs",
    "cpus_running": "[--by-user] CPUs of running jobs",
    "cpus_pending": "[--by-user] CPUs requested by pending jobs",
    "gpus_running": "[--by-user] GPUs of running jobs",
    "gpus_pending": "[--by-user] GPUs requested by pending jobs",
    "partitions": "[--by-user] 'partition:run/pend/other' for each partition",
    "<partition>": "[--by-user] run/pend/other jobs in the partition with that name",
}
USER_COLUMNS = [
    "name",
    "jobs_running",
    "jobs_pending",
    "jobs_other",
    "cpu_used",
    "gpu_used",
]
USER_HEADERS = {
    "name": "User", "jobs_running": "Run", "jobs_pending": "Pend",
    "jobs_other": "Other", "cpu_used": "CPUs run", "gpu_used": "GPUs run",
}  # fmt: skip
DEFAULT_COLUMNS = [
    "name", "state", "nodes", "nodes_idle", "nodes_mixed", "nodes_alloc",
    "nodes_drain", "nodes_down", "nodes_other", "cpu", "cpu_free", "gpu",
    "gpu_free", "mem", "mem_free", "jobs_running", "jobs_pending", "jobs_other",
]  # fmt: skip
HEADERS = {
    "name": "Partition", "cpu": "CPU use/tot", "cpu_free": "CPU free",
    "gpu": "GPU use/tot", "gpu_free": "GPU free", "mem": "GiB use/tot",
    "mem_free": "GiB free", "jobs_running": "Jobs R", "jobs_pending": "Jobs P",
    "jobs_other": "Jobs O",
}  # fmt: skip


def get_profile_fields() -> Dict[str, str]:
    return dict(FIELDS)


def flat_rows(stats: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One flat dict per partition with every name in FIELDS (numbers are ints)."""
    rows = []
    for name, p in sorted(stats.items()):
        row: Dict[str, Any] = {
            "name": name,
            "state": p["state"],
            "max_time": p["max_time"],
            "nodes": p["nodes"]["total"],
            **{f"nodes_{g}": n for g, n in p["nodes"]["groups"].items()},
            **{f"jobs_{k}": n for k, n in p["jobs"].items()},
        }
        for who in ("users", "accounts"):
            row[f"{who}_total"] = len(p[who])
            for k in ("running", "pending", "other"):
                row[f"{who}_{k}"] = sum(1 for c in p[who].values() if c[k])
        for r, scale in (("cpu", 1), ("gpu", 1), ("mem", GIB)):
            x = p["resources"].get(r) or _res()
            used, total = x["used"] // scale, x["total"] // scale
            row.update(
                {
                    r: f"{used}/{total}" if total else "-",
                    f"{r}_used": used,
                    f"{r}_total": total,
                    f"{r}_free": x["free"] // scale,
                }
            )
        rows.append(row)
    return rows


def _heading(c: str, mode: Optional[str], titles: Dict[str, str]) -> str:
    """Column title; with no mode asked for, the historic default."""
    if mode is None:
        return titles.get(c, "").split("|")[0] or c
    return column_title(c, "short" if mode == "short" else "full", titles)


def csv_lines(
    rows: List[Dict[str, Any]],
    columns: List[str],
    sep: str,
    titles: Dict[str, str] = HEADERS,
    mode: Optional[str] = None,
) -> List[str]:
    head = (
        [] if mode == "none" else [sep.join(_heading(c, mode, titles) for c in columns)]
    )
    return head + [sep.join(str(r.get(c, "")) for c in columns) for r in rows]


def print_stats(
    stats: Dict[str, Any],
    rows: List[Dict[str, Any]],
    columns: List[str],
    template: Optional[str] = None,
    styles: Optional[Dict[str, str]] = None,
    users: bool = False,
    accounts: bool = False,
    states: bool = False,
    zebra: bool = False,
    mode: Optional[str] = None,
    titles: Optional[Dict[str, str]] = None,
) -> None:
    titles = HEADERS if titles is None else titles
    if not stats:
        console.print("[red]No partitions found.[/red]")
        return
    if template:
        for line in format_rows(template, rows, header=mode, titles=titles):
            console.print(line)
    else:
        table = Table(
            title="Partition statistics",
            box=SIMPLE_HEAVY,
            show_header=mode != "none",
            row_styles=["", "on rgb(30,40,60)"] if zebra else None,
        )
        for c in columns:
            table.add_column(
                (
                    _heading(c, mode or "full", titles)
                    if mode or c in titles
                    else c.replace("_", " ").title()
                ),
                justify="left" if c in ("name", "state", "max_time") else "right",
                no_wrap=True,
                style=(styles or {}).get(c, ""),
            )
        for r in rows:
            table.add_row(*(str(r.get(c, "")) for c in columns))
        console.print(table)
    for name, p in sorted(stats.items()):
        if states:
            console.print(
                f"[partition]{name}[/partition] node states: "
                + (
                    ", ".join(f"{k}={v}" for k, v in sorted(p["node_states"].items()))
                    or "-"
                )
            )
            console.print(
                f"[partition]{name}[/partition] job states: "
                + (
                    ", ".join(f"{k}={v}" for k, v in sorted(p["job_states"].items()))
                    or "-"
                )
            )
        for what, on in (("users", users), ("accounts", accounts)):
            if not on or not p[what]:
                continue
            t = Table(title=f"{name}: {what}", box=SIMPLE_HEAVY)
            t.add_column(what[:-1])
            for c in ("Run", "Pend", "Other", "CPUs run", "GPUs run"):
                t.add_column(c, justify="right")
            for who, r in sorted(
                p[what].items(),
                key=lambda kv: (-kv[1]["running"], -kv[1]["pending"], kv[0]),
            ):
                t.add_row(
                    who,
                    *(
                        str(r[k])
                        for k in ("running", "pending", "other", "cpus", "gpus")
                    ),
                )
            console.print(t)
