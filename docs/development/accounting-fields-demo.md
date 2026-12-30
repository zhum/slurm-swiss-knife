# Optional accounting fields across Slurm schemas

*2026-12-29T16:54:21Z by Showboat 0.6.1*
<!-- showboat-id: d12288c9-9b73-4030-84f8-83f80041aa13 -->

Profile mappings: associations tres_decay_half_life -> tres.decay.half_life; QoS max_jobs_count -> limits.max.jobs.count, max_tres_minutes_total -> limits.max.tres.minutes.total, tres_decay_half_life -> limits.tres.decay.half_life; users default_qos -> numeric default.qos ID. Use these flat names in columns and templates, and --list-fields RESOURCE for discovery. Zero values and resource type/name identities are preserved. Job counts distinguish INFINITE from unset; TRES units remain unchanged. Native JSON is untouched. This demo uses synthetic records and mocked native commands, with no cluster access.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
import json
from unittest.mock import patch
from slurm_cli.utils.associations import Association
from slurm_cli.utils.qos import Qos
from slurm_cli.utils.users import User

tres = [{"type": "gres", "name": "gpu", "count": 0}]
examples = [
    (Association, "associations", [
        {"account": "demo", "tres": {"decay": {"half_life": tres}}},
        {"account": "legacy"},
    ], "account,tres_decay_half_life",
       "{account} decay={tres_decay_half_life}"),
    (Qos, "qos", [
        {"name": "normal", "limits": {
            "max": {"jobs": {"count": {"set": True, "number": 0}},
                    "tres": {"minutes": {"total": tres}}},
            "tres": {"decay": {"half_life": tres}}}},
        {"name": "unlimited", "limits": {"max": {"jobs": {
            "count": {"set": False, "infinite": True, "number": 0}}}}},
        {"name": "legacy"},
    ], "name,max_jobs_count,max_tres_minutes_total,tres_decay_half_life",
       "{name} jobs={max_jobs_count} minutes={max_tres_minutes_total} decay={tres_decay_half_life}"),
    (User, "users", [
        {"name": "alice", "default": {"qos": 0}},
        {"name": "legacy"},
    ], "name,default_qos", "{name} default_qos={default_qos}"),
]
with patch("slurm_cli.utils.features.supports", return_value=True):
    for resource, kind, rows, columns, template in examples:
        data = {kind: rows}
        with patch("subprocess.run") as native:
            native.return_value.stdout = json.dumps(data)
            print(kind + " templates:")
            resource.show(profile_str=f"{kind}.template={template}")
            print(kind + " CSV:")
            resource.show(style="csv", profile_str=f"{kind}.columns={columns}")
            with patch(resource.__module__ + ".console.print_json") as output:
                resource.show(style="json")
            assert json.loads(output.call_args.args[0]) == data
print("Native JSON preserved for all three resources: True")
PY
```

```output
associations templates:
demo decay=gres/gpu=0
legacy decay=-
associations CSV:
Account;Tres_Decay_Half_Life
demo;gres/gpu=0
legacy;
qos templates:
normal jobs=0 minutes=gres/gpu=0 decay=gres/gpu=0
unlimited jobs=INFINITE minutes=- decay=-
legacy jobs=- minutes=- decay=-
qos CSV:
Name;Max Jobs Count;Max Tres Minutes Total;Tres Decay Half Life
normal;0;gres/gpu=0;gres/gpu=0
unlimited;INFINITE;-;-
legacy;-;-;-
users templates:
alice default_qos=0
legacy default_qos=-
users CSV:
Name;Default Qos
alice;0
legacy;-
Native JSON preserved for all three resources: True
```
