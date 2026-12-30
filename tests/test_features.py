"""Saved Slurm capabilities, execution guards, and adaptive query behavior."""

import json
import subprocess

import pytest


def test_sbatch_inventory_is_cached_and_required_for_old_cache_validation(
    slurm_features, clients
):
    f = slurm_features
    report = f.get_features()
    assert report["tools"]["sbatch"]["status"] == "ok"
    assert "--kv" in report["tools"]["sbatch"]["options"]
    count = len(clients)
    f._memory.clear()
    assert f.get_features() == report
    assert len(clients) == count
    assert [argv for argv in clients if argv[0] == "sbatch"] == [
        ["sbatch", "--help"],
        ["sbatch", "--version"],
    ]
    report["tools"].pop("sbatch")
    assert not f._valid(report)


SCONTROL_HELP = """scontrol [<OPTION>] [<COMMAND>]
    Valid <OPTION> values are:
     -h, --help             Show help
     -V, --version          Show version
     --json[=data_parser]   Produce JSON output
     -d, --details          More detail
    Valid <COMMAND> values are:
     show <ENTITY> [<ID>]   display state
     update <SPEC>         update state
     hold <job_list>        hold jobs
     version               show version
     write config <file>   write config

  <ENTITY> may be "job", "node", "partition", "reservation", "config"
"""
SACCTMGR_HELP = """sacctmgr [<OPTION>] [<COMMAND>]
    Valid <OPTION> values are:
     -h or --help: show help
     -i or --immediate: commit changes
     --json[=data_parser]: Produce JSON
     -p or --parsable: pipe-delimited output
    Valid <COMMAND> values are:
     list <ENTITY>    list entries
     add <ENTITY>     add entries
     modify <ENTITY>  modify entries
     delete <ENTITY>  delete entries
     show             same as list

  <ENTITY> may be "account", "association", "event", "qos", "user"

  <SPECS> are different for each command entity pair.
       list account - Names=, Format=
       add account - Name=, Description=
       modify user - (set options) DefaultQOS=,
                     (where options) Names=
"""


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch, tmp_path):
    from slurm_cli.utils import features

    features._memory.clear()
    monkeypatch.setattr(features, "cache_dir", lambda: str(tmp_path) + "/")
    monkeypatch.setattr(features, "_identity", lambda: {"cluster": "test"})
    yield features
    features._memory.clear()


@pytest.fixture
def clients(monkeypatch):
    calls = []

    def run(argv, **kwargs):
        calls.append(list(argv))
        if argv[-1] == "--version":
            output = "slurm 26.11.1\n"
        elif argv[-1] == "--help":
            output = {
                "scontrol": SCONTROL_HELP,
                "sacctmgr": SACCTMGR_HELP,
                "squeue": "Usage: squeue\n -h, --noheader\n -o, --format=<format>\n"
                " -t, --states=<states>\n -u, --user=<users>\n --only-job-state\n",
                "sinfo": "Usage: sinfo\n -h, --noheader\n -o, --format=<format>\n",
                "scancel": "Usage: scancel\n -u, --user=<users>\n",
                "sacct": "Usage: sacct\n --helpformat\n --format=<fields>\n"
                " --jobs=<ids>\n --parsable2\n --noheader\n",
                "swait": "Usage: swait [OPTIONS] [jobid[.stepid]]\n"
                " --follow\n --timeout=SECS\n --quiet\n --verbose\n",
                "sbatch": "Usage: sbatch [OPTIONS] script\n --kv=<json>\n --help\n",
            }[argv[0]]
        elif argv == ["sacct", "--helpformat"]:
            output = "JobID JobName State ExitCode SlurmRC SLUID\n"
        elif argv[-1] == "--json":
            # These paths advertise --json globally but return plain text.
            output = (
                "not JSON"
                if argv[1:3] in (["show", "config"], ["list", "event"])
                else json.dumps(
                    {
                        "jobs": [],
                        "nodes": [],
                        "partitions": [],
                        "reservations": [],
                        "accounts": [],
                        "associations": [],
                        "users": [],
                        "qos": [],
                        "coordinators": [],
                        "sinfo": [],
                        "errors": [],
                    }
                )
            )
        else:
            output = "101\n102\n"
        return subprocess.CompletedProcess(argv, 0, output, "")

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_one_check_is_saved_across_processes_and_refresh_replaces_it(
    slurm_features, clients
):
    f = slurm_features
    first = f.get_features()
    count = len(clients)
    assert count
    assert f.get_features() == first
    assert len(clients) == count
    f._memory.clear()  # A later CLI process reads the same file.
    assert f.get_features() == first
    assert len(clients) == count
    f.get_features(refresh=True)
    assert len(clients) == count * 2
    assert all(
        a[-1] in {"--help", "--version", "--json", "--helpformat"}
        or a == ["squeue", "--only-job-state", "-h", "-o", "%i"]
        for a in clients
    )
    assert not any(
        a[1] in {"hold", "update", "add", "modify", "delete"} for a in clients
    )


def test_swait_inventory_is_saved_and_missing_tool_invalidates_cache(
    slurm_features, clients
):
    f = slurm_features
    report = f.get_features()
    assert report["tools"]["swait"]["status"] == "ok"
    assert report["tools"]["swait"]["version"] == "26.11.1"
    assert "--follow" in report["tools"]["swait"]["options"]
    count = len(clients)
    f._memory.clear()
    assert f.get_features() == report
    assert len(clients) == count
    assert clients.count(["swait", "--help"]) == 1
    report["tools"].pop("swait")
    assert not f._valid(report)


def test_sacct_inventory_is_saved_and_old_cache_is_rejected(slurm_features, clients):
    f = slurm_features
    report = f.get_features()
    assert report["tools"]["sacct"]["fields_status"] == "ok"
    assert report["tools"]["sacct"]["fields"] == [
        "ExitCode",
        "JobID",
        "JobName",
        "SLUID",
        "SlurmRC",
        "State",
    ]
    assert clients.count(["sacct", "--helpformat"]) == 1
    f._memory.clear()
    assert f.get_features() == report
    assert clients.count(["sacct", "--helpformat"]) == 1
    report["tools"]["sacct"]["fields"] = [42]
    assert not f._valid(report)
    report["tools"].pop("sacct")
    assert not f._valid(report)


@pytest.mark.parametrize("failure", ["timeout", "invalid"])
def test_sacct_field_probe_failure_keeps_native_report(
    slurm_features, clients, monkeypatch, failure
):
    f = slurm_features
    original = subprocess.run

    def run(argv, **kwargs):
        if argv == ["sacct", "--helpformat"]:
            if failure == "timeout":
                raise subprocess.TimeoutExpired(argv, 1)
            return subprocess.CompletedProcess(argv, 0, "not a field inventory", "")
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    report = f.get_features()
    assert report["tools"]["sacct"]["fields"] == []
    assert report["tools"]["sacct"]["fields_status"] != "ok"
    assert f.supports(["sacct"])


def test_detects_commands_entities_options_and_per_command_json(
    slurm_features, clients
):
    f = slurm_features
    assert f.supports(["scontrol", "hold", "123"])
    assert not f.supports(["scontrol", "reboot", "node1"])
    assert f.supports(["scontrol", "show", "nodes", "--json"])
    assert not f.supports(["scontrol", "show", "topoconf"])
    assert not f.supports(["scontrol", "show", "config", "--json"])
    assert not f.supports(["sacctmgr", "list", "event", "--json"])
    assert f.supports(["sacctmgr", "--", "show", "users", "--json"])
    assert f.supports(["sacctmgr", "-i", "create", "account", "name=test"])
    assert f.supports(["squeue", "-t", "RUNNING", "-h", "-o", "%i"])
    assert not f.supports(["squeue", "--unknown-option"])
    assert not f.supports(["sacctmgr", "modify", "event", "name=test"])


def test_guard_blocks_unsupported_commands_before_subprocess(slurm_features, clients):
    f = slurm_features
    f.get_features()
    count = len(clients)
    with pytest.raises(f.UnsupportedFeature) as exc:
        f.run_slurm(["scontrol", "reboot", "node1"], check=True)
    assert "recheck-features" in str(exc.value)
    assert len(clients) == count
    result = f.run_slurm(["scontrol", "hold", "123"], capture_output=True, text=True)
    assert result.stdout == "101\n102\n"
    assert clients[-1] == ["scontrol", "hold", "123"]


def test_rejected_option_does_not_echo_values(slurm_features, clients):
    with pytest.raises(slurm_features.UnsupportedFeature) as exc:
        slurm_features.run_slurm(["scontrol", "update", "--unknown=PRIVATE_VALUE"])
    assert "PRIVATE_VALUE" not in str(exc.value)


def test_flat_tool_filters_do_not_bypass_saved_format_failure(slurm_features, clients):
    report = slurm_features.get_features()
    report["tools"]["sinfo"]["options"].extend(["--json", "-p"])
    report["tools"]["sinfo"]["json"][""] = "invalid_json"
    assert not slurm_features.supports(["sinfo", "-p", "cpu", "--json"])


def test_local_version_remains_available_without_slurm(slurm_features, clients):
    from click.testing import CliRunner

    from slurm_cli.cli import main

    slurm_features.get_features()["tools"]["scontrol"]["status"] = "not_installed"
    count = len(clients)
    result = CliRunner().invoke(main, ["version"])
    assert result.exit_code == 0
    assert "slurm-cli" in result.output
    assert len(clients) == count


def test_environment_change_and_corrupt_cache_cause_new_check(
    slurm_features, clients, monkeypatch, tmp_path
):
    f = slurm_features
    f.get_features()
    count = len(clients)
    monkeypatch.setattr(f, "_identity", lambda: {"cluster": "other"})
    f.get_features()
    assert len(clients) == count * 2
    for path in tmp_path.glob("*features*.json"):
        path.write_text('{"schema": 1, "tools": []}')
    f._memory.clear()
    f.get_features()
    assert len(clients) == count * 3


def test_failed_discovery_is_unknown_and_never_enables_features(
    slurm_features, monkeypatch
):
    def fail(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, 1)

    monkeypatch.setattr(subprocess, "run", fail)
    assert not slurm_features.supports(["scontrol", "hold", "123"])
    report = slurm_features.get_features()
    assert report["tools"]["scontrol"]["status"] == "timeout"


def test_simultaneous_first_runs_share_one_check(slurm_features, clients, monkeypatch):
    import time
    from concurrent.futures import ThreadPoolExecutor

    original = slurm_features._collect
    count = []

    def collect():
        count.append(1)
        time.sleep(0.03)
        return original()

    monkeypatch.setattr(slurm_features, "_collect", collect)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: slurm_features.get_features(), range(2)))
    assert results[0] == results[1]
    assert len(count) == 1


def test_json_probe_requires_the_expected_payload(slurm_features, clients, monkeypatch):
    original = subprocess.run

    def run(argv, **kwargs):
        if argv[-1] == "--json":
            return subprocess.CompletedProcess(argv, 0, '{"errors": []}', "")
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    assert not slurm_features.supports(["scontrol", "show", "nodes", "--json"])


def test_advertised_fast_option_is_disabled_when_controller_probe_fails(
    slurm_features, clients, monkeypatch
):
    original = subprocess.run

    def run(argv, **kwargs):
        if "--only-job-state" in argv:
            return subprocess.CompletedProcess(argv, 1, "", "RPC not supported")
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    report = slurm_features.get_features()
    assert "--only-job-state" in report["tools"]["squeue"]["options"]
    assert not slurm_features.supports(["squeue", "--only-job-state"])


def test_cache_write_failure_keeps_detected_features_usable(
    slurm_features, clients, monkeypatch
):
    def fail(*args):
        raise OSError("read only")

    monkeypatch.setattr(slurm_features, "write_json_atomic", fail)
    assert slurm_features.supports(["scontrol", "hold", "123"])


def test_json_checks_do_not_save_record_values(slurm_features, clients, tmp_path):
    slurm_features.get_features()
    saved = json.loads(next(tmp_path.glob("*features*.json")).read_text())
    assert saved["tools"]["scontrol"]["status"] == "ok"
    assert '"jobs": []' not in json.dumps(saved)


def test_cli_hides_and_blocks_unsupported_commands_and_aliases(slurm_features, clients):
    from click.testing import CliRunner

    from slurm_cli.cli import main

    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "recheck-features" in result.output
    assert "reboot" not in result.output
    assert "hold" in result.output
    count = len(clients)
    for name in ("reboot", "reb"):
        result = runner.invoke(main, [name, "node1"])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
    assert len(clients) == count


def test_disabled_resource_cannot_be_loaded_directly_from_cache(
    slurm_features, clients, monkeypatch, tmp_path
):
    from slurm_cli.utils.resources import Resource

    report = slurm_features.get_features()
    report["tools"]["scontrol"]["json"]["show node"] = "invalid_json"
    cache = tmp_path / "nodes.json"
    cache.write_text('{"node1": {"state": ["IDLE"]}}')
    monkeypatch.setitem(Resource.CACHE_FILES, "nodes", str(cache))
    with pytest.raises(slurm_features.UnsupportedFeature):
        Resource.cached_resource("nodes")


def test_cli_recheck_refreshes_and_reports_machine_readable_results(
    slurm_features, clients
):
    from click.testing import CliRunner

    from slurm_cli.cli import main

    slurm_features.get_features()
    count = len(clients)
    result = CliRunner().invoke(main, ["recheck-features"])
    assert result.exit_code == 0, result.output
    assert len(clients) == count * 2
    report = json.loads(result.output)
    assert report["tools"]["scontrol"]["version"] == "26.11.1"


@pytest.mark.parametrize("optimized", [False, True])
def test_state_and_all_job_queries_select_saved_fast_path(
    slurm_features, clients, optimized
):
    from slurm_cli.utils.job_filter import (
        _get_all_jobs,
        _get_jobs_by_state,
        _get_jobs_by_user,
    )

    report = slurm_features.get_features()
    if not optimized:
        report["tools"]["squeue"]["options"].remove("--only-job-state")
    clients.clear()
    assert _get_all_jobs() == ["101", "102"]
    assert _get_jobs_by_state("RUNNING") == ["101", "102"]
    assert all(("--only-job-state" in argv) == optimized for argv in clients)
    assert "RUNNING" in clients[-1]
    clients.clear()
    _get_jobs_by_user("alice")
    assert "--only-job-state" not in clients[-1]  # User filtering needs full records.


def test_config_json_falls_back_to_text_without_invalid_json_call(
    slurm_features, clients, monkeypatch
):
    from slurm_cli.utils import slurm_config
    from slurm_cli.utils.slurm_config import Config

    slurm_features.get_features()
    calls, outputs = [], []

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(
            argv, 0, "ClusterName = test\nMaxJobCount = 10\n", ""
        )

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(
        slurm_config.console,
        "print_json",
        lambda text: outputs.append(json.loads(text)),
    )
    Config.show(style="json")
    assert calls == [["scontrol", "show", "config"]]
    assert outputs == [{"ClusterName": "test", "MaxJobCount": "10"}]


def test_event_query_selects_saved_text_fallback(
    slurm_features, clients, monkeypatch, tmp_path
):
    from slurm_cli.utils.events import Event

    slurm_features.get_features()
    clients.clear()
    Event._fetch_events()
    assert len(clients) == 1
    assert "--json" not in clients[0]


def test_generated_command_completion_excludes_unsupported_commands(
    slurm_features, clients
):
    from slurm_cli.utils.prefix_utils import (
        generate_bash_command_case,
        get_all_command_names,
    )

    names = get_all_command_names().split()
    assert "recheck-features" in names
    assert "reboot" not in names
    assert "hold" in names
    assert 'cmd="reboot"' not in generate_bash_command_case()


def test_option_values_are_interpreted_per_client(slurm_features, clients):
    f = slurm_features
    report = f.get_features()
    report["tools"]["sacctmgr"]["options"].append("-n")
    report["tools"]["scontrol"]["options"].append("-o")
    assert f.supports(["sacctmgr", "-n", "show", "users", "--json"])
    assert f.supports(["scontrol", "-o", "show", "nodes", "--json"])


def test_unsupported_negative_filter_aborts_instead_of_broadening_targets(
    slurm_features, clients
):
    from slurm_cli.utils.job_filter import resolve_job_filters

    report = slurm_features.get_features()
    report["tools"]["squeue"]["options"].remove("-u")
    with pytest.raises(slurm_features.UnsupportedFeature):
        resolve_job_filters(["ALL", "not:user=alice"])


def test_node_query_chooses_text_when_json_is_unavailable(
    slurm_features, clients, monkeypatch
):
    from slurm_cli.utils.node_filter import _get_nodes_by_state

    report = slurm_features.get_features()
    report["tools"]["scontrol"]["json"]["show node"] = "invalid_json"
    report["tools"]["sinfo"]["options"].extend(["-t", "-N"])
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "node1\nnode2\n", "")

    monkeypatch.setattr(subprocess, "run", run)
    assert _get_nodes_by_state("idle") == "node1,node2"
    assert len(calls) == 1
    assert calls[0][0] == "sinfo"


def test_refresh_is_not_overridden_by_legacy_event_flag(
    slurm_features, clients, monkeypatch, tmp_path
):
    from slurm_cli.utils.events import Event

    flag = tmp_path / ".slurm_cli_events_no_json"
    flag.write_text("JSON unavailable")
    slurm_features.get_features(refresh=True)["tools"]["sacctmgr"]["json"][
        "list event"
    ] = "ok"
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, '{"events": []}', "")

    monkeypatch.setattr(subprocess, "run", run)
    assert Event._fetch_events() == []
    assert len(calls) == 1
    assert "--json" in calls[0]


def test_show_resource_is_disabled_before_reading_old_data(
    slurm_features, clients, monkeypatch
):
    from click.testing import CliRunner

    from slurm_cli.cli import main
    from slurm_cli.utils.resources import Resource

    report = slurm_features.get_features()
    report["tools"]["scontrol"]["json"]["show node"] = "invalid_json"

    def cached(*args, **kwargs):
        pytest.fail("Disabled resource must not read stale cached data")

    monkeypatch.setattr(Resource, "cached_resource", cached)
    result = CliRunner().invoke(main, ["show", "nodes"])
    assert result.exit_code != 0
    assert "recheck-features" in result.output
