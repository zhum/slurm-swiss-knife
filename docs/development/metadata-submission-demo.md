# Submission and completed-job JSON metadata

*2026-12-30T00:13:56Z by Showboat 0.6.1*
<!-- showboat-id: da38ed78-c514-4853-9af0-62167f126224 -->

Offline examples with a synthetic script, saved client capabilities, and mocked native execution. No job is submitted and no accounting record is modified. Batch metadata is validated and forwarded to sbatch; historical metadata goes explicitly to sacctmgr modify job. Slurm still owns server permissions, ended-job validation, and database persistence. Put sbatch wrapper options before SCRIPT; use #SBATCH directives for scheduling.

```bash
PYTHONPATH=src PYTHONWARNINGS=ignore /usr/bin/python3 - <<'PY'
import json
import subprocess
from pathlib import Path
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

report={"tools":{
    "sbatch":{"status":"ok","version":"26.11.1","options":["--kv"],
              "commands":[],"json":{},"checks":{}},
    "sacctmgr":{"status":"ok","version":"26.11.1","options":["-i"],
                "commands":["modify job"],"json":{},"checks":{}},
    "scontrol":{"status":"not_installed"}
}}
runner=CliRunner()
def native(argv, **kwargs):
    print("Native argv:",json.dumps(argv))
    output="Submitted batch job 42\n" if argv[0]=="sbatch" else "Modified job 42\n"
    return subprocess.CompletedProcess(argv,0,output,"")

with runner.isolated_filesystem():
    script="job script.sh"
    Path(script).write_text("#!/bin/bash\n#SBATCH --partition=normal\nhostname\n")
    with patch.object(features,"get_features",return_value=report):
        with patch("subprocess.run") as run:
            result=runner.invoke(main,["sbatch","--dry-run",'--kv={"project":"science"}',script])
            assert result.exit_code==0,result.output
            print(result.output,end="")
            run.assert_not_called()
        with patch("subprocess.run",side_effect=native) as run:
            result=runner.invoke(main,["submit",'--kv={"project":"science"}',script,"A B","--kv=script option"])
            assert result.exit_code==0,result.output
            print(result.output,end="")
            run.assert_called_once()
        with patch("subprocess.run",side_effect=native) as run:
            result=runner.invoke(main,["update","jobs","42",'KV={"reviewed":true}',"--accounting","--cluster","example","--yes"])
            assert result.exit_code==0,result.output
            print(result.output,end="")
            assert run.call_args.args[0][0]=="sacctmgr"
            run.assert_called_once()
        with patch("subprocess.run") as run:
            result=runner.invoke(main,["update","jobs","42","KV=","--accounting","--dry-run"])
            assert result.exit_code==0,result.output
            print(result.output,end="")
            result=runner.invoke(main,["update","jobs","user=alice","KV={}","--accounting","--dry-run"])
            assert result.exit_code!=0
            print("Broad accounting filters blocked before execution")
            result=runner.invoke(main,["sbatch","--kv=[]","--dry-run",script])
            assert result.exit_code!=0
            print("Non-object submission metadata blocked before execution")
            run.assert_not_called()
        error=subprocess.CalledProcessError(1,"sacctmgr",stderr="Job has not ended")
        with patch("subprocess.run",side_effect=error) as run:
            result=runner.invoke(main,["update","jobs","42","KV={}","--accounting","--yes"])
            assert result.exit_code!=0 and "Job has not ended" in result.output
            run.assert_called_once()
            print("Native accounting refusal returned without fallback")
        report["tools"]["sbatch"]["options"].clear()
        report["tools"]["sacctmgr"]["version"]="24.05.5"
        with patch("subprocess.run") as run:
            result=runner.invoke(main,["sbatch","--kv={}","--dry-run",script])
            assert result.exit_code!=0 and "recheck-features" in result.output
            result=runner.invoke(main,["update","jobs","42","KV={}","--accounting","--dry-run"])
            assert result.exit_code!=0 and "recheck-features" in result.output
            result=runner.invoke(main,["sbatch","--dry-run",script])
            assert result.exit_code==0,result.output
            print("Legacy clients reject new metadata operations; plain submission remains available")
            run.assert_not_called()
PY
```

```output
DRY RUN: sbatch '--kv={"project":"science"}' -- 'job script.sh'
Native argv: ["sbatch", "--kv={\"project\":\"science\"}", "--", "job script.sh", "A B", "--kv=script option"]
Submitted batch job 42
Native argv: ["sacctmgr", "-i", "modify", "job", "where", "JobID=42", "Cluster=example", "set", "KV={\"reviewed\":true}"]
Modified job 42
DRY RUN: sacctmgr -i modify job where JobID=42 set KV=
Broad accounting filters blocked before execution
Non-object submission metadata blocked before execution
Native accounting refusal returned without fallback
Legacy clients reject new metadata operations; plain submission remains available
```
