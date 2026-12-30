# Optional node fields across Slurm versions

*2026-12-29T02:25:09Z by Showboat 0.6.1*
<!-- showboat-id: 2aad55af-1119-47cf-b93a-61ad060a293e -->

Use --list-fields nodes to discover fields, and slurm-cli show nodes --profile-str="nodes.columns=name,topology,suspend_time,kv" to select them. The ten added fields support templates, tables, and CSV. Numeric flag objects preserve zero, display INFINITE when flagged, and leave unset values empty. TLS time remains Unix seconds. Structured resources/KV use compact JSON; node CSV quotes special characters. The following synthetic records demonstrate old/new schemas offline; no cluster is contacted and raw JSON remains intact.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
import copy
import csv
import io
import json
from contextlib import redirect_stdout
from unittest.mock import patch
from slurm_cli.utils.nodes import Node

records = {
    "legacy": {"state": ["IDLE"]},
    "modern": {
        "topology": "fabric-a",
        "cert_flags": ["TOKEN_SET"],
        "suspend_time": {"set": True, "infinite": False, "number": 0},
        "tls_cert_last_renewal": {"set": True, "number": 1735689600},
        "kv": {"rack": "r1", "note": "gpu;fast"},
    },
    "unlimited": {"suspend_time": {"set": False, "infinite": True, "number": 0}},
}
original = copy.deepcopy(records)
print("Template:")
Node.show(data=records, profile_str=(
    "nodes.template={name} topology={topology} suspend={suspend_time} "
    "tls={tls_cert_last_renewal}"))
print("CSV:")
out = io.StringIO()
with redirect_stdout(out):
    Node.show(data=records, style="csv",
              profile_str="nodes.columns=name,suspend_time,kv")
print(out.getvalue(), end="")
rows = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter=";"))
modern = next(row for row in rows if row["NodeName"] == "modern")
assert modern["suspend_time"] == "0"
assert json.loads(modern["kv"]) == records["modern"]["kv"]
with patch("slurm_cli.utils.nodes.console.print_json") as output:
    Node.show(data=records, style="json")
assert json.loads(output.call_args.args[0]) == original
assert records == original
print("Raw JSON and input records preserved: True")
PY
```

```output
Template:
legacy topology=- suspend=- tls=-
modern topology=fabric-a suspend=0 tls=1735689600
unlimited topology=- suspend=INFINITE tls=-
CSV:
NodeName;suspend_time;kv
legacy;;
modern;0;"{""rack"":""r1"",""note"":""gpu;fast""}"
unlimited;INFINITE;
Raw JSON and input records preserved: True
```
