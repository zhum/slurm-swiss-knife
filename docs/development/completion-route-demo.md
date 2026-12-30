# Check Bash completion against native Slurm routes

*2026-12-30T21:47:44Z by Showboat 0.6.1*
<!-- showboat-id: c693348c-9975-4b20-9c39-19b5bdc26990 -->

These tests generate the Bash completion script, emulate tab completion, and invoke the CLI with a mocked Slurm subprocess. An independent table defines the expected native arguments for every resource in the default `get` and `show` suggestions. The tests also check both inspect flags, the event filter, and the messages for archive and dump requests.

```bash
python3 - <<'PYCODE'
import re
import subprocess

result = subprocess.run(
    ["make", "--no-print-directory", "test",
     "PYTEST_ARGS=-q tests/test_diagnostic_resources.py -k 'completed or exports_are'"],
    capture_output=True, text=True, check=True,
)
match = re.search(r"\b\d+ passed\b", result.stdout)
assert match, result.stdout
print(match.group(0))
PYCODE
```

```output
9 passed
```

The same fixture supplies a temporary user cache for job exclusions and generates completion after each test selects a TRES capability profile. The tests verify that a completed exclusion removes the right job, that dry-run performs only the lookup, and that completed TRES actions reach the native update command. The legacy case exits without calling Slurm.

```bash
python3 - <<'PYCODE'
import re
import subprocess

result = subprocess.run(
    ["make", "--no-print-directory", "test",
     "PYTEST_ARGS=-q tests/test_job_completion_routes.py tests/test_tres_draining.py -k completed"],
    capture_output=True, text=True, check=True,
)
match = re.search(r"\b\d+ passed\b", result.stdout)
assert match, result.stdout
print(match.group(0))
PYCODE
```

```output
6 passed
```

The accounting cases follow completed fields through both `sacct -o` and `sacct --format=…`. They also cover Bash splitting the equals sign into its own word, check that `sacct -P` leaves field completion available and that `swa --follow` is offered only to clients that support it. Each result is checked against the native argument list.

```bash
python3 - <<'PYCODE'
import re
import subprocess

result = subprocess.run(
    ["make", "--no-print-directory", "test",
     "PYTEST_ARGS=-q tests/test_sacct.py tests/test_swait.py -k completion"],
    capture_output=True, text=True, check=True,
)
match = re.search(r"\b\d+ passed\b", result.stdout)
assert match, result.stdout
print(match.group(0))
PYCODE
```

```output
8 passed
```

The file completion tests follow paths containing spaces through the submit and load aliases. They check that the metadata and declarative flags are offered only when the client supports them, and inspect the final arguments with Slurm mocked.

```bash
python3 - <<'PYCODE'
import re
import subprocess

result = subprocess.run(
    ["make", "--no-print-directory", "test",
     "PYTEST_ARGS=-q tests/test_accounting_load.py tests/test_metadata_submission.py "
     "-k 'test_completed_accounting_file_and_import_mode or test_completed_batch_script_and_metadata_flag'"],
    capture_output=True, text=True, check=True,
)
match = re.search(r"\b\d+ passed\b", result.stdout)
assert match, result.stdout
print(match.group(0))
PYCODE
```

```output
4 passed
```

The topology and task placement cases test the generated Bash suggestions against the saved client capabilities. They follow `get topoconf`, `get drainedtres` and `tasknode` to their native routes. The drained TRES listing remains available when the client supports the listing but lacks `--exact`.

```bash
python3 - <<'PYCODE'
import re
import subprocess

result = subprocess.run(
    ["make", "--no-print-directory", "test",
     "PYTEST_ARGS=-q tests/test_topology_queries.py tests/test_tasknode.py -k completion"],
    capture_output=True, text=True, check=True,
)
match = re.search(r"\b\d+ passed\b", result.stdout)
assert match, result.stdout
print(match.group(0))
PYCODE
```

```output
9 passed
```

The write-resource tests use the add, modify and del aliases. They compare each action's suggestions against its supported resources, then follow a completed partition to the exact native arguments. All native writes are mocked.

```bash
python3 - <<'PYCODE'
import re
import subprocess

result = subprocess.run(
    ["make", "--no-print-directory", "test",
     "PYTEST_ARGS=-q tests/test_write_resource_completion.py"],
    capture_output=True, text=True, check=True,
)
match = re.search(r"\b\d+ passed\b", result.stdout)
assert match, result.stdout
print(match.group(0))
PYCODE
```

```output
3 passed
```
