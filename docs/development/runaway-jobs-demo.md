# List runaway Slurm jobs

*2026-12-17T18:17:04Z by Showboat 0.6.1*
<!-- showboat-id: 738501ad-97d7-4e5e-b851-37ca402eda27 -->

Run `slurm-cli get runawayjobs` to list jobs whose end time is missing from Slurm accounting. The aliases `runaway`, `runa`, and `bad` use the same route. The command declines the repair prompt. The test below substitutes a mock for `sacctmgr` and checks the exact command and response sent to it.

```bash
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m pytest -qq -p no:cacheprovider --disable-warnings tests/test_cli_extended.py -k get_runawayjobs_lists_without_committing
```

```output
...                                                                      [100%]
```
