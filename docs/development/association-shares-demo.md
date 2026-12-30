# Association shares across Slurm schemas

*2026-12-29T00:44:04Z by Showboat 0.6.1*
<!-- showboat-id: 2480d4ba-bf39-4c69-8baf-de1ec9bd19e7 -->

Use `slurm-cli show associations --profile-str='associations.columns=account,shares_raw'`, or `--profile-str='associations.template={account} {shares_raw}'`. Both old integer shares and new structured shares render consistently. The parent flag overrides all other flags; infinite means resetting fairshare to its default of one share, so it displays as default rather than unlimited. Unset values display as - (empty in CSV). JSON output retains the original flags and values.

The following development-checkout example uses /usr/bin/python3 and a mocked sacctmgr response. No cluster is contacted.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
import copy
import json
from unittest.mock import patch
from slurm_cli.utils.associations import Association, console
from slurm_cli.utils import features

values = [100, 0, {"set": True, "number": 0},
          {"set": False, "number": 99}, {"infinite": True},
          {"parent": True, "infinite": True, "set": True, "number": 99}]
data = {"associations": [{"account": "demo", "shares_raw": v} for v in values]}
original = copy.deepcopy(data)
with patch.object(features, "supports", return_value=True):
    with patch("subprocess.run") as client:
        client.return_value.stdout = json.dumps(data)
        with patch.object(Association, "_get_column_config",
                          return_value=(["shares_raw"], {}, None, None, True)):
            print("CSV display:")
            Association.show(style="csv")
        with patch.object(Association, "_get_column_config",
                          return_value=(["shares_raw"], {}, "{shares_raw}", None, True)):
            print("Template display:")
            Association.show()
        with patch.object(console, "print_json") as output:
            Association.show(style="json")
        assert json.loads(output.call_args.args[0]) == original
        print("Original shares preserved in JSON: True")
PY
```

```output
CSV display:
Shares_Raw
100
0
0

default
parent
Template display:
100
0
0
-
default
parent
Original shares preserved in JSON: True
```
