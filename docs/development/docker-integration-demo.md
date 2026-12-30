# Plan a real Slurm release matrix

*2026-12-30T19:54:31Z by Showboat 0.6.1*
<!-- showboat-id: 95f33504-1ddf-469f-9d63-e08dceee6928 -->

These examples run from the repository root. They validate the generated release plans and the runner's unit tests without starting Docker containers. Real interoperability tests use `make integration`; see the Docker integration guide for live coverage and retained artifacts.

```bash
/usr/bin/python3 - <<'PYCODE'
import json
import subprocess
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as directory:
    result = subprocess.run(
        ["make", "--no-print-directory", "integration",
         "SLURM_VERSIONS=24.05.5 26.11.1",
         "INTEGRATION_ARGS=--dry-run --output-dir " + directory],
        capture_output=True, text=True, check=True,
    )
    plans = json.loads(result.stdout.split("\n", 1)[1])
    assert len({plan["project"] for plan in plans}) == 2
    for plan in plans:
        compose = json.loads(Path(plan["compose_file"]).read_text())
        tag = "SLURM_TAG=slurm-" + plan["version"].replace(".", "-") + "-1"
        assert tag in plan["build_slurm"]
        assert all("container_name" not in service and "ports" not in service
                   for service in compose["services"].values())
        assert all(not volume.get("external")
                   for volume in compose["volumes"].values())
        print(plan["version"] + ": " + tag)
    print("Two isolated projects; no fixed container names, external volumes or host ports")
PYCODE
```

```output
24.05.5: SLURM_TAG=slurm-24-05-5-1
26.11.1: SLURM_TAG=slurm-26-11-1-1
Two isolated projects; no fixed container names, external volumes or host ports
```

```bash
/usr/bin/python3 - <<'PYCODE'
import re
import subprocess

result = subprocess.run(
    ["make", "--no-print-directory", "test",
     "PYTEST_ARGS=-q tests/test_docker_integration_runner.py"],
    capture_output=True, text=True, check=True,
)
match = re.search(r"\b(\d+) passed\b", result.stdout)
assert match, result.stdout
print("Runner regression tests:", match.group(0))
PYCODE
```

```output
Runner regression tests: 13 passed
```

Run the actual matrix with `make integration`. To reuse the existing newer base image, run `make integration SLURM_VERSIONS=26.11.1 INTEGRATION_ARGS=--skip-slurm-build`. Release identity is still checked. Each run prints its artifact directory and writes summary.json. Containers and volumes belong only to that run and are removed on success or failure unless --keep is selected.
