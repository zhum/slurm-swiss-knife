# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.3] - 2026-12-17

### Added

- Ship a commented output profile example with the package and point to it in CLI help.
- Support partition `NodeSets` in output profiles. Default pretty output hides `NodeSets=ALL`.

## [1.2.2] - 2026-12-04

### Added

- `slurm-cli skill` prints the Claude Code skill file (`slurm-cli skill > ~/.claude/skills/slurm-cli/SKILL.md`); the file now ships inside the package

## [1.2.1] - 2026-12-04

### Fixed

- Python 3.9: 1.2.0 failed at startup (`TypeError` on `Dict[str, Any] | None`); annotations use `Optional` again, and a test guards against `|` in annotations

## [1.2.0] - 2026-12-03

### Added

- `show users auser` and `show accounts aaccount`: only users that have a job (any state, any partition) and only accounts that include such users
- `show jobs auser=NAME` / `aaccount=NAME`: same as `user=` / `account=`, but completion offers only users and accounts that have jobs

### Changed

- Jobs and nodes are cached for 30 seconds (other resources: 10 minutes); `-t/--cache-timeout` still sets one timeout for all
- Removed unused dependencies `click-aliases`, `rapidfuzz` and `Levenshtein` (still installed through `fast-autocomplete[levenshtein]`)
- `show` command: one table-driven dispatch instead of 24 near-identical calls (no behaviour change)
- The bash autocomplete generator moved from `cli.py` to `utils/autocomplete_script.py` (output is byte-identical)
- A failing scontrol/sacctmgr call ends the command with `sys.exit(1)` (the `exit` builtin is missing under `python -S`)

### Fixed

- A truncated or damaged cache file is refreshed instead of crashing; caches are written atomically
- `show jobs` with `nodes=`, `jobname=`, `reservation=` or `not:` filters prints one table and reads the job cache once (was one table and one full parse per job)

## [1.1.3] - 2026-12-03

### Fixed

- `show jobs` filters behave like squeue again: comma lists (`user=a,b`, `partition=gpu,cpu`),
  state short codes (`state=PD`, `state=pd,r`) and values with spaces (`'name=my job'`)
- Caches are now per user: `$TMPDIR/slurm_cli-UID/` (mode 0700) instead of shared `/tmp/slurm_cli_*`.
  On a shared login node a second user no longer fails with `PermissionError` (always hit by
  `pstats`). A directory owned by someone else or a symlink is never used. Autocomplete reads the
  new location and ignores files it does not own
- An unknown header mode (`SLURM_CLI_HEADER`, `RES.header`) warns on stderr, not stdout (JSON/CSV stay valid)

### Changed

- Template output is formatted in one pass when no field needs shared widths
- Old `/tmp/slurm_cli_*.json` cache files are no longer used and can be deleted

## [1.1.2] - 2026-12-03

### Fixed

- Autocomplete: `pstats` options (`--header`, `--style`, `-o` fields, flags, partition names) and
  `--header` values for other commands are completed instead of falling back to file names

## [1.1.1] - 2026-12-03

### Fixed

- `show jobs user=X` (and `account=`, `partition=`, `state=`, `name=`) now filters scontrol data
  and prints one table; COMPLETED jobs still known to slurmctld are no longer missed (squeue
  hides them). `user`/`account`/`name` match exactly, `partition` by list membership
- Autocomplete: `key=<TAB>` no longer repeats the key (`user=user=`) when bash splits `=` into its own word

## [1.1.0] - 2026-12-03

### Added

- **`pstats` command** — per-partition statistics, like `sinfo` but richer:
  - node counts by group (idle/mixed/alloc/drain/down/other);
  - jobs running/pending/other, and how many distinct users and accounts have jobs in each group;
  - CPU/GPU/memory used/total/free (idle capacity of drained/down nodes is not counted as free).
  - `--users`/`--accounts` add per-user/account job tables, `--states` adds raw node/job states,
    `--by-user` (`-U`) is a user-centric view (one row per user, or per partition+user pair when
    the format uses a `partition` field).
  - `-o/--format` selects columns/templates (`pstats.columns=...`); `-o help` lists the fields.
  - `--json`/`--csv` for scripting; optional partition names restrict the output.
- Header line for custom templates: `--header=full|short|trunc`, `-H`, `--no-header`,
  `RESOURCE.header=MODE`, `RESOURCE.titles.FIELD=Full|Short`, `SLURM_CLI_HEADER`. Works for all
  resources via `format_rows`; for `pstats` it also sets table/CSV titles. Short titles are curated for known fields and generated for the rest
- Optional width in output templates: `{field:WIDTH}` (`-`/`+`/`=` alignment, `!` truncation,
  `+` minimum width across all rows); `{field::}` is a shortcut for `{field:0+}` (alignment as
  `{field::+}` or `{field:+:}`)
- **`burstbuffer` command** — Show burst buffer configuration via `scontrol burstbuffer`
- **`daemons` command** — Show running Slurm daemons via `scontrol daemons`
- **`dwstat` command** — Show DataWarp burst buffer status via `scontrol dwstat`
- **`topology` command** — Show network topology via `scontrol topology`
- **`setdebugflags` command** (alias: `sdf`) — Enable/disable slurmctld/slurmd debug flag categories with `+FLAG`/`-FLAG` syntax; supports `nodes=` with node filter expressions
- **`schedloglevel` command** (alias: `sll`) — Set scheduler log verbosity level with autocomplete for valid values
- **`drain=REGEXP` node filter** — Short alias for `drainreason=REGEXP`; filters nodes by drain reason matching a case-insensitive regular expression; supported everywhere node filters are accepted (drain, undrain, reboot, cancel-reboot, setdebug, setdebugflags)
- **Autocomplete: command prefix disambiguation** — When a command name is itself a prefix of another command (e.g., `setdebug` vs `setdebugflags`), typing the exact shorter name now shows both as completions instead of prematurely completing to the shorter one
- **Autocomplete: `nodes=` sub-filter for `drain=`** — Typing `nodes=drain=<TAB>` shows `nodes=drain=REGEXP` as a hint in setdebug/setdebugflags completion

### Fixed

- Inline profile strings: `;` followed by a setting with several dots (`res.styles.field=...`) now starts a new setting
- **Autocomplete cache with `./slurm-cli`** — `_slurm_ensure_cache` now tries `${COMP_WORDS[0]}` (the invoked binary) before falling back to `slurm-cli` in PATH, so cache population works when invoking via a local path

- **User Update Implementation**: Full `User.update()` method with:
  - Simple mode: `modify users NAME set key=value`
  - WHERE/SET mode: `modify users key=value set newkey=newvalue`
  - Admin level validation (none/admin/operator only)
  - `newname` option for renaming users
  
- **QoS Update Implementation**: Full `Qos.update()` method with:
  - Simple mode: `modify qos NAME set key=value`
  - WHERE/SET mode: `modify qos key=value set newkey=newvalue`
  - PreemptMode validation (OFF/CANCEL/GANG/REQUEUE/SUSPEND/WITHIN)

- **QoS Options Constants**: `QOS_OPTIONS`, `QOS_FLAGS`, `PREEMPT_MODE_VALUES` for autocomplete and validation

- **Account Options Constants**: `ACCOUNT_OPTIONS` for autocomplete and validation

- **User Update Constants**: `USER_UPDATE_SET_OPTIONS`, `USER_UPDATE_WHERE_OPTIONS`, `VALID_ADMIN_LEVELS`

- **QoS Autocomplete**: Tab completion for QoS create/update with flags and preempt mode values

- **Account Autocomplete**: Tab completion for account create/update with filter options and `set` keyword

- **User Autocomplete**: Tab completion for user create/update with filter/set options and admin level values

- **Account Update Modes**: Two update scenarios:
  1. Simple: `modify accounts NAME key=value [...]`
  2. WHERE/SET: `modify accounts key=value [...] set newkey=newvalue [...]`

- **Account Filters**: Filter accounts by field (e.g., `show accounts organization=nvidia`)

- **Profile Fields Refactoring**: Moved `RESOURCE_FIELDS` into resource classes via `get_profile_fields()` method

- **Reservation Aliases**: `start=` and `end=` as aliases for `starttime=` and `endtime=`

- **Global Confirmation Skip**: `-y`/`--yes` option for delete/update commands

- **User Filtering**: Filter aliases for user show (`defaultaccount`, `account`, `adminlevel`, `user`)

- **Mock sacctmgr Enhancements**: Support for create, modify, delete commands with flag handling

### Fixed

- Fixed `Qos.create()`, `Account.create()`, `Node.create()`, `User.create()` missing `verbose` parameter
- Fixed autocomplete registration for `./slurm-cli` invocation
- Fixed user filtering with nested JSON fields

## [0.1.0] - 2025-12-15

### Added

- Initial release
- CLI tool for Slurm cluster management
- Autocomplete functionality for commands and parameters
- Support for managing partitions, nodes, jobs, users, QoS, accounts, and reservations
- Interactive command-line interface
- Rich console output with Click and Rich libraries
- Fast autocomplete with fuzzy matching
- Modern Python packaging structure with src layout
- Comprehensive test suite with pytest
- Pre-commit hooks configuration
- Type hints support with py.typed marker
- Documentation improvements
- CI/CD configuration with GitHub Actions
- Development tools: black, isort, flake8, mypy
- Tox configuration for multi-environment testing

- **Output Profiles** for customizing pretty output format
  - Profile files loaded from `/etc/slurm/cli.profiles` or `~/.config/slurm-cli.profiles`
  - `--profile` CLI option to select named profile (default, compact, minimal, oneline, detailed)
  - `--profile-str` CLI option for inline profile specification
  - Customizable columns and styles per resource type
  - Template-based output with Rich markup support
  - Template syntax: `{field}` for values, `[color]text[/color]` for styling, `\n` for newlines
  - Example: `accounts.template=[cyan]{name}[/cyan] - {description}`

- **SLURM Mock System** for testing without a real cluster
  - Mock command scripts (`mocks/scontrol`, `sacctmgr`, `squeue`, `sinfo`) supporting both JSON and text formats
  - Recording script (`utils/record_slurm_outputs.sh`) to capture real SLURM outputs
  - Comprehensive documentation (`mocks/README.md`, `utils/MOCK_USAGE.md`)
  - Support for 15+ SLURM commands (nodes, partitions, reservations, qos, accounts, users, jobs, config)
  - CI/CD ready - add `mocks/` to PATH for testing without cluster access

- Python utility `utils/show_part.py` - converted from bash/awk for partition statistics display

### Changed

- Migrated to Poetry for dependency management and packaging
- Updated project structure to follow modern Python packaging standards
- Renamed project from slurm-swiss-knife to slurm-cli
- Enhanced pyproject.toml with proper Poetry configuration and metadata
- Updated package name from slurm_swiss_knife to slurm_cli

### Fixed

- Improved package structure and organization
- Better separation of source code and tests
- Enhanced development workflow
