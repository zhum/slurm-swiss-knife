"""Compatibility checks for the standalone Slurm audit tools."""

import json
from subprocess import CompletedProcess, TimeoutExpired

import pytest

HELP = """scontrol [<OPTION>] [<COMMAND>]
    Valid <COMMAND> values are:
     hold <job_list>          prevent a job from starting
     show <ENTITY> [<ID>]     display state
     power down <nodelist>
           up <nodelist>
     write config <optional filename>

  <ENTITY> may be "config", "job",
       or "topology"

  <ID> may be a configuration parameter name.
"""


def test_collection_keeps_field_shapes_without_record_values(monkeypatch):
    from utils import collect_slurm_audit as collector

    outputs = {
        ("scontrol", "--version"): "slurm 26.05.1",
        ("scontrol", "--help"): HELP,
        (
            "scontrol",
            "show",
            "job",
            "--json",
        ): """
            {"jobs": [{"name": "PRIVATE", "details": {"count": 1}},
                      {"name": null, "extra": true}],
             "meta": {"plugin": {"data_parser": "data_parser/v0.0.46"}}}
        """,
        ("scontrol", "show", "partitions", "--details"): (
            "PartitionName=PRIVATE NodeSets=ALL"
        ),
        ("sacct", "--helpformat"): "JobID    Account\nState",
    }

    def run(argv, **kwargs):
        key = tuple(argv)
        assert argv[1] not in {"hold", "power", "write"}
        if key not in outputs:
            raise TimeoutExpired(argv, kwargs["timeout"])
        return CompletedProcess(argv, 0, outputs[key], "")

    monkeypatch.setattr(collector.subprocess, "run", run)
    snapshot = collector.collect(1)
    assert snapshot["tools"]["scontrol"] == "26.05.1"
    assert snapshot["commands"]["paths"] == [
        "hold",
        "power down",
        "power up",
        "show config",
        "show job",
        "show topology",
        "write config",
    ]
    jobs = snapshot["probes"]["scontrol show job --json"]
    assert jobs["parser"] == "data_parser/v0.0.46"
    assert jobs["fields"]["$/jobs/[]/name"] == ["null", "string"]
    assert jobs["fields"]["$/jobs/[]/details/count"] == ["integer"]
    assert jobs["fields"]["$/jobs/[]/extra"] == ["boolean"]
    assert snapshot["probes"]["scontrol show partitions --details"]["fields"] == {
        "$/NodeSets": ["string"],
        "$/PartitionName": ["string"],
    }
    assert snapshot["probes"]["sacct --helpformat"]["fields"]["$/JobID"] == ["format"]
    assert snapshot["probes"]["sinfo --json"]["status"] == "timeout"
    assert "PRIVATE" not in str(snapshot)


def test_collects_swait_help_without_starting_a_wait(monkeypatch):
    from utils import collect_slurm_audit as collector

    calls = []

    def run(argv, **kwargs):
        calls.append(tuple(argv))
        if argv[0] != "swait":
            raise FileNotFoundError()
        output = (
            "slurm 26.11.1\n"
            if argv[1] == "--version"
            else "Usage: swait [OPTIONS] [jobid[.stepid]]\n --follow\n --timeout=SECS\n"
        )
        return CompletedProcess(argv, 0, output, "")

    monkeypatch.setattr(collector.subprocess, "run", run)
    snapshot = collector.collect(1)
    assert snapshot["tools"]["swait"] == "26.11.1"
    assert snapshot["inventories"]["swait"]["options"] == ["--follow", "--timeout"]
    assert [argv for argv in calls if argv[0] == "swait"] == [
        ("swait", "--version"),
        ("swait", "--help"),
    ]


def test_compare_reports_drift_and_unavailable_samples():
    from utils.audit_slurm import compare

    before = {
        "commands": {"status": "ok", "paths": ["show job", "hold"]},
        "probes": {
            "jobs": {
                "status": "ok",
                "fields": {
                    "$/jobs": ["array"],
                    "$/jobs/[]": ["object"],
                    "$/jobs/[]/id": ["integer"],
                    "$/jobs/[]/old": ["string"],
                },
            },
            "nodes": {
                "status": "ok",
                "fields": {
                    "$/nodes": ["array"],
                    "$/nodes/[]": ["object"],
                    "$/nodes/[]/name": ["string"],
                },
            },
            "accounts": {"status": "ok", "fields": {"$/accounts": ["array"]}},
        },
    }
    after = {
        "commands": {"status": "ok", "paths": ["show job", "show config"]},
        "probes": {
            "jobs": {
                "status": "ok",
                "fields": {
                    "$/jobs": ["array"],
                    "$/jobs/[]": ["object"],
                    "$/jobs/[]/id": ["string"],
                    "$/jobs/[]/new": ["boolean"],
                },
            },
            "nodes": {"status": "ok", "fields": {"$/nodes": ["array"]}},
            "accounts": {"status": "command_failed"},
        },
    }
    report = compare(before, after)
    assert report["commands"] == {"added": ["show config"], "missing": ["hold"]}
    assert report["probes"]["jobs"] == {
        "added": ["$/jobs/[]/new"],
        "missing": ["$/jobs/[]/old"],
        "changed_types": {"$/jobs/[]/id": {"before": ["integer"], "after": ["string"]}},
    }
    assert report["probes"]["nodes"]["unobserved"] == ["$/nodes/[]", "$/nodes/[]/name"]
    assert "missing" not in report["probes"]["nodes"]
    assert report["probes"]["accounts"] == {"before": "ok", "after": "command_failed"}


def test_project_coverage_reports_candidates_from_record_fields():
    from utils.audit_slurm import project_coverage

    snapshot = {
        "commands": {"status": "ok", "paths": ["show job", "show step"]},
        "probes": {
            "scontrol show job --json": {
                "status": "ok",
                "fields": {
                    "$/jobs/[]/job_id": ["integer"],
                    "$/jobs/[]/extra": ["object"],
                    "$/jobs/[]/extra/nested": ["string"],
                },
            }
        },
    }
    report = project_coverage(snapshot, {"jobs": {"Job_ID": "Job ID"}})
    assert report["commands_without_mapped_wrapper"] == ["show step"]
    assert report["observed_fields_without_same_name_profile_entry"] == {
        "jobs": ["extra"]
    }


def test_extended_inventory_and_private_samples(monkeypatch, tmp_path):
    from utils import collect_slurm_audit as c

    def probe(argv, timeout):
        if argv[-1] == "--version":
            return {"status": "ok"}, "slurm 26.11.1"
        if argv[-1] == "--help":
            return {
                "status": "ok"
            }, " --json[=parser]  JSON\n -h, --help  help\n" + HELP
        if tuple(argv) == ("scontrol", "show", "job", "--json"):
            return {"status": "ok"}, json.dumps(
                {
                    "jobs": [
                        {"name": "PRIVATE", "job_state": ["RUNNING"]},
                        {"name": "PRIVATE", "job_state": ["RUNNING"]},
                        {
                            "name": "PRIVATE",
                            "job_state": ["PENDING"],
                            "extra": {"set": False},
                        },
                    ]
                }
            )
        return {"status": "command_failed"}, ""

    monkeypatch.setattr(c, "probe", probe)
    directory = tmp_path / "samples"
    snapshot = c.collect(1, samples_dir=directory, sample_limit=2)
    assert snapshot["schema"] == 1
    assert "--json" in snapshot["inventories"]["scontrol"]["options"]
    assert snapshot["probes"]["scontrol show job --json"]["record_counts"] == {
        "jobs": 3
    }
    assert "PRIVATE" not in json.dumps(snapshot)
    sample = json.loads((directory / "scontrol-show-job.json").read_text())
    assert len(sample["jobs"]) == 2
    assert any("extra" in row for row in sample["jobs"])
    assert directory.stat().st_mode & 0o777 == 0o700
    assert (directory / "scontrol-show-job.json").stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        c.collect(1, samples_dir=directory, sample_limit=2)


def test_inventory_diff_legacy_is_unknown():
    from utils.audit_slurm import compare

    old = {"commands": {"status": "ok", "paths": []}, "probes": {}}
    new = dict(
        old,
        inventories={
            "squeue": {"status": "ok", "options": ["--only-job-state"], "paths": []}
        },
    )
    diff = compare(old, new)
    assert diff["inventories"]["squeue"] == {"before": "not_collected", "after": "ok"}
    older = dict(
        old, inventories={"squeue": {"status": "ok", "options": [], "paths": []}}
    )
    assert compare(older, new)["inventories"]["squeue"]["options"]["added"] == [
        "--only-job-state"
    ]


def test_private_output_never_overwrites(monkeypatch, tmp_path):
    from utils import collect_slurm_audit as c

    destination = tmp_path / "snapshot.json"
    monkeypatch.setattr("sys.argv", ["collector", "--output", str(destination)])
    monkeypatch.setattr(c, "collect", lambda *args: {"schema": 1})
    c.main()
    assert json.loads(destination.read_text()) == {"schema": 1}
    assert destination.stat().st_mode & 0o777 == 0o600
    with pytest.raises(SystemExit):
        c.main()
    assert json.loads(destination.read_text()) == {"schema": 1}


def test_positive_sample_limit_required():
    from utils.collect_slurm_audit import collect

    with pytest.raises(ValueError):
        collect(1, sample_limit=0)


def test_check_fails_for_empty_records_even_without_schema_drift(monkeypatch, capsys):
    from utils import audit_slurm as audit

    snapshot = {
        "schema": 1,
        "tools": {},
        "commands": {"status": "ok", "paths": []},
        "inventories": {},
        "probes": {
            "squeue --json": {
                "status": "ok",
                "fields": {"$": ["object"], "$/jobs": ["array"]},
                "record_counts": {"jobs": 0},
            }
        },
    }
    monkeypatch.setattr(audit, "load", lambda path: snapshot)
    monkeypatch.setattr(
        "sys.argv", ["audit", "new.json", "--baseline", "old.json", "--check"]
    )
    assert audit.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["collection_gaps"]["squeue --json"]["empty_records"] == ["jobs"]
