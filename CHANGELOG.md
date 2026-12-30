# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.5] - 2026-12-30

### Added

- `--inspect` (`-i`) prints shell-quoted native Slurm commands to stderr while
  keeping command results on stdout.
- Regression checks cover Bash completion, native command routing, and dry-run
  behavior across top-level commands and advertised resources.

### Fixed

- Preview exact native arguments for resource listings, creation, updates,
  deletion, and other Slurm commands. Feature rechecks preview their probe plan
  without running probes or refreshing the saved report.
- Route `get resources` to the accounting software-resource list, and remove
  archive and dump listings from Bash completion.
- Render empty reservation listings without errors in text, JSON, and CSV.
- Keep Bash write-command completions limited to resources supported by each action.
- Route `get stats` and `show stats` to native accounting database statistics,
  preserving Slurm permission errors and nonzero exit status.
- Complete problems, licenses, TRES and transaction listings; fix license and
  runaway-job aliases and honor dry-run for runaway-job reports.
- Preserve event query errors as nonzero exits and pass through multiple filters.
- Explain that dumps require an explicit native accounting export, rather than
  reporting an advertised resource as missing.

## [1.2.4] - 2026-12-30

### Added

- Saved Slurm capability checks, explicit rechecks, and legacy query fallbacks.
- Local job/step commands, topology and drained-TRES views, task-node lookup,
  accounting reports, batch submission, step-aware waits, and accounting imports.
- JSON metadata submission, display and editing, per-device TRES draining, and
  newer node, partition, association, QoS and accounting fields and setters.
- Release inventory collectors, executable usage demos, Makefile check targets,
  and isolated Docker integration tests across real Slurm releases.

### Fixed

- Apply partition changes instead of only echoing native commands.
- Reject invalid settings and exclusions before writes; report native failures
  with nonzero exits and reject unsupported custom hold reasons.
- Scope caches to cluster context and query, expire resource name lists and event
  caches, and preserve successful empty refreshes.
- Preserve literal JSON metadata in colored templates and CSV output.
- Correct multidimensional hostlists, bulk job controls, resource help,
  autocomplete, accounting write validation, mock capability probes and lint setup.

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

### Fixed

- Inline profile strings: `;` followed by a setting with several dots (`res.styles.field=...`) now starts a new setting

## [1.0.5] - 2026-12-02

### Added

- Optional width in output templates: `{field:WIDTH}` with `-`/`+`/`=` alignment,
  `!` truncation and `+` minimum width (widest value across all rows)

## [1.0.4] - 2026-12-01

### Fixed

- `version` command no longer crashes when package metadata is unavailable

## [1.0.3] - 2026-12-01

### Changed

- Renamed `list-resources` command to `resources`
- `list` and `ls` are now aliases of `show` (alongside `get`)

### Fixed

- `assoc_mgr` now runs `scontrol show assoc_mgr` (was invalid `scontrol assoc_mgr`)

## [1.0.2] - 2026-05-24

### Fixed

- fixed dependency for fast-autocomplete[levenshtein]

## [1.0.0] - 2026-05-05

### Fixed

- **Delete Jobs Without Arguments**: `slurm-cli delete jobs` now shows help instead of silently exiting
  - Displays syntax, examples, and available filter options
  - Added `delete` action to jobs resource definition
  - Shows "No jobs found" message when filter matches no jobs

- **Resource Type Guessing**: `slurm-cli show 62792` now correctly shows job 62792
  - Removed strict resource validation to allow job IDs and resource names directly
  - Numeric values are automatically recognized as job IDs
  - Usernames are automatically detected: `slurm-cli show username` shows user info

- **Time Value Parsing**: Fixed parsing of time values like `1:00:00` in update commands
  - Previously failed due to incorrect handling of optional regex groups

- **List Value Validation**: Fixed validation of enum-style arguments (e.g., `state=drain`)
  - Previously failed due to spaces in valid value lists not being stripped

### Changed

- **--dry-run Option**: All scontrol/sacctmgr commands now support the `--dry-run` flag
  - Works with: `drain`, `undrain`, `reboot`, `cancel_reboot`, `hold`, `release`, `top`, `requeue`, `suspend`
  - Also works with: `reconfigure` (confreload), `ping`, `takeover`, `token`
  - Also works with `update` command for all resources (partitions, nodes, jobs, users, qos, etc.)
  - Shows the actual slurm command that would be executed
  - Can be placed anywhere on command line: `slurm-cli update part batch state=drain --dry-run`
  - Also works as global option: `slurm-cli --dry-run reboot partition=gpu`

- **Improved Help Output**: Action commands now show cleaner resource lists
  - Usage line shows `RESOURCE` metavar instead of long list of all choices
  - Epilog lists available resources for each action with aliases
  - Only resources supporting the action are shown (e.g., `delete -h` excludes associations)
  - Added `--list-fields/-L` option to `show` command for resource-level field listing
    - `slurm-cli show jobs --list-fields` - shows fields available for jobs
    - `slurm-cli show --list-fields` - shows all available fields
- **Refactored Prefix Matching**: Command and resource names now use dynamically computed shortest unique prefixes
  - Created `prefix_utils.py` module with `PrefixMatcher` class and `compute_shortest_unique_prefixes` function
  - Centralized command definitions in `COMMANDS` configuration with aliases and descriptions
  - Centralized resource definitions in `RESOURCES` configuration with aliases, descriptions, and action help (syntax, examples, options)
  - Merged `RESOURCE_HELP` from `cli.py` into `RESOURCES` in `prefix_utils.py` - single source of truth
  - Added `get_resource_help()` and `get_resources_epilog()` functions to retrieve help info for resources and actions
  - Bash autocomplete patterns are now generated from config instead of hardcoded
  - CLI argument parsing uses the same prefix matching logic as autocomplete
  - All prefixes computed to avoid conflicts (e.g., `undrain` doesn't match `update`)

### Added

- **Diagnostics Commands**: Added scontrol informational commands
  - `burstbuffer` (alias: `bb`) - Show burst buffer information
  - `daemons` (alias: `dae`) - Show running Slurm daemon names
  - `dwstat` - Show DataWarp status
  - `topology` (alias: `top`) - Show network topology
  - `batch-script` (alias: `bscript`) - Show batch script for a job
  - `write_config` (alias: `wconf`) - Write current configuration to file with autocomplete for path
- **Debug Commands**: Control Slurm debug output at runtime
  - `setdebug` (alias: `sdbg`) - Set debug level for slurmctld/slurmd
  - `setdebugflags` (alias: `sdbgf`) - Set/clear debug flags for slurmctld
  - `schedloglevel` (alias: `slog`) - Get or set scheduler log level with autocomplete for valid values
- **Control Commands**: Added scontrol commands with shortest unique prefix support
  - `reconfigure` (aliases: reconf, confreload) - Force slurmctld to re-read configuration
  - `ping` (alias: pi) - Check if slurmctld is responding
  - `takeover` (alias: tak) - Cause backup slurmctld to take over as primary
  - `version` (alias: ver) - Show slurm-cli and Slurm version
  - `token` (alias: tok) - Generate JWT authentication token with lifespan/username options
    - Supports time formats: `1h`, `30m`, `1:30:00`, `1-12:00:00`, `infinite`
  - `assoc_mgr` - Display slurmctld's internal cache for associations, users, QOS
    - Options: `users=`, `accounts=`, `qos=`, `flags={users|assoc|qos}`
    - User filters: `users=account=research` resolves to users in the account
  - `drain` (alias: dr) - Drain nodes with optional reason
  - `undrain` (aliases: undr, resume) - Undrain/resume nodes
  - `reboot` (alias: reb) - Reboot nodes with optional asap, nextstate, and reason
  - `cancel_reboot` (alias: cancel_reb) - Cancel pending reboot on nodes
- **Job Control Commands**: Added commands to manage job execution state
  - `hold` (alias: hol) - Hold jobs with optional reason (-r, --reason, or reason=) and user hold (-u, --user for scontrol uhold)
  - `release` (alias: rel) - Release held jobs
  - `top` - Move jobs to top of queue
  - `requeue` (alias: req) - Requeue jobs (restart from beginning)
  - `suspend` (alias: sus) - Suspend running jobs
  - All job control commands support job filters: user=, account=, partition=, state=, name=, jobname=
  - `jobname=REGEX` - filter jobs by name using regex pattern (case-insensitive)
  - Exclusion filters: not:user=, not:account=, not:partition=, not:state=, not:name=, not:jobname=
  - Example: `slurm-cli hold partition=gpu not:user=admin` holds all GPU jobs except admin's
- **Node Filter Exclusions**: Prefix filters with `not:` to exclude nodes
  - `not:partition=gpu` - exclude nodes from GPU partition
  - `not:state=drain` - exclude drained nodes
  - `not:user=admin` - exclude nodes running admin's jobs
  - `not:reservation=maint` - exclude nodes in maintenance reservation
  - `not:drainreason=pattern` - exclude nodes with reason matching regex
  - Example: `slurm-cli drain partition=gpu not:reservation=maint` drains GPU nodes except reserved ones
  - Note: Uses `not:` prefix to avoid conflicts with CLI option parsing (`-`) and bash tilde expansion (`~`)
- **Drain Reason Filter for Nodes**: Added `drainreason=REGEX` filter to select nodes by drain reason
  - Matches node reason field against a regex pattern (case-insensitive)
  - Uses `drainreason=` to avoid conflict with drain command's `reason=` parameter
  - Example: `slurm-cli drain drainreason="Not responding" reason="Re-drain"` - redrain unresponsive nodes
  - Example: `slurm-cli undrain drainreason=".*temp.*"` - undrain nodes with temperature-related reasons
- **Unified Node Filter Support**: All commands accepting node lists now support full node filter syntax
  - `show nodes`, `show events`, `drain`, `undrain`/`resume`, `reboot`, `cancel_reboot`
  - Multiple filters use AND (intersection) logic: `partition=gpu state=drain` -> nodes in gpu AND drained
  - Supports exclusions: `slurm-cli show nodes state=drain 'not:drainreason=HC.*'`
  - Events also support node filters: `slurm-cli show events partition=gpu`
- **Format Option Alias**: Added `-o`/`--format` as alias for `--profile-str`
  - Autocomplete now shows available fields for each resource type
- **Account Tree View**: Added tree mode for accounts with `-T`/`--tree`
  - `slurm-cli show accounts -T` - display accounts in hierarchical tree format
  - Shows account names, descriptions, organizations, and coordinators
- **Profile Field Listing**: New `--list-fields` option to show available profile fields
  - `slurm-cli --list-fields` - list fields for all resources
  - `slurm-cli --list-fields=users` - list fields for a specific resource
  - Shows field names, descriptions, and syntax help
- **Profile Sorting**: Sort output by any column with `+` or `-` suffix
  - `name+` - sort ascending by name
  - `priority-` - sort descending by priority
  - Example: `slurm-cli show accounts --profile-str='name+,description'`
  - Example: `slurm-cli show jobs --profile-str='job_id-,user_name,job_state'`
  - First sort marker wins if multiple are specified
  - Hierarchical resources (associations with `--tree`) sort within each level
- **Jobs Resource**: New `jobs` resource for viewing and managing Slurm jobs
  - `slurm-cli show jobs` - list jobs with filters (user=, state=, partition=, account=, nodes=, reservation=)
  - `slurm-cli update jobs JOBID key=value` - update job properties
  - `slurm-cli delete jobs JOBID [JOBID...]` - cancel jobs (supports multiple IDs)
  - `slurm-cli delete jobs user=NAME` - cancel all jobs for a user (uses `scancel -u`)
  - Mixed deletion: `slurm-cli delete jobs 12345 user=john state=pending` - combines IDs and filters
  - Supports all output styles (pretty, json, csv) and profiles
  - Profile fields: job_id, user_name, partition, job_state, start_time, endlimit, node_count, gres, reason
  - `endlimit` shows end_time if known, otherwise time_limit
  - Aliases: `job`, `j`
- **Partition/Reservation Node Modification**: Add or remove nodes incrementally
  - `nodes+=` - add nodes to partition/reservation
  - `nodes-=` - remove nodes from partition/reservation
  - Example: `slurm-cli update partitions gpu nodes+=node001,node002`
  - Supports node filters: `slurm-cli update partitions gpu nodes+=state=idle`
- **Partition Options**: Complete set of partition update options with autocomplete
  - All options in lowercase: `state`, `maxtime`, `allowaccounts`, `denyqos`, etc.
  - Account/QoS options autocomplete with actual values
  - Resource limits: `maxnodes`, `minnodes`, `maxcpuspernode`, `maxmempercpu`, etc.
  - Access control: `allowaccounts`, `denyaccounts`, `allowqos`, `denyqos`, `allowgroups`
  - Priority: `prioritytier`, `priorityjobfactor`, `preemptmode`, `gracetime`
  - Flags: `hidden`, `lln`, `oversubscribe`, `reqresv`, `rootonly`, etc.
- **Job Filter Syntax**: Select jobs by filter for delete and update operations
  - `user=<name>` - jobs by a specific user
  - `account=<name>` - jobs charged to a specific account
  - `partition=<name>` - jobs in a specific partition
  - `state=<state>` - jobs with a specific state (pending, running, etc.)
  - `name=<pattern>` - jobs matching a name pattern
  - `nodes=<nodelist>` - jobs running on specific nodes
  - `reservation=<name>` - jobs using a specific reservation
  - Example: `slurm-cli delete jobs user=john state=pending`
  - Example: `slurm-cli update jobs partition=gpu priority=100`
- **Autocomplete Cache Auto-Update**: Cache is automatically refreshed when missing or outdated
  - Set `SLURM_CLI_NO_CACHE_UPDATE=1` to disable automatic updates
  - Cache timeout: 60 seconds
- **Single-Key Confirmations**: All confirmation prompts (y/N) respond immediately without requiring Enter
- **Node Filter Syntax**: Select nodes by filter instead of explicit names
  - `nodes=partition=NAME` - nodes from a partition
  - `nodes=state=STATE` - nodes by state (idle, alloc, drain, etc.)
  - `nodes=user=USERNAME` - nodes running user's jobs
  - `nodes=reservation=NAME` - nodes in a reservation
  - Works anywhere `nodes=` is accepted (partitions, reservations, etc.)
- **Association Create Command**: Create user associations with `slurm-cli create associations`
  - Supports positional username or `name=`/`user=` syntax
  - Accepts all association options (account, partition, qos, fairshare, limits)
- **User Create `name=` Syntax**: Allow `name=username` anywhere in create arguments
- **User Create Validation**: Warns if account/wckey not specified, prompts for confirmation
- **Tree View for Associations**: `--tree` option for hierarchical display
  - `--indent` option for custom indentation string
- **Resource-Specific Help**: Context-aware `--help` for action+resource combinations
  - Shows syntax, examples, and available options for each resource type
  - Example: `slurm-cli add coord --help` shows coordinator-specific help
- **Global Dry-Run Mode**: `SLURM_CLI_DRYRUN` env var and `--dry-run`/`--no-dry-run` options
  - Set `SLURM_CLI_DRYRUN=y` to enable dry-run globally
  - Use `--no-dry-run` to override env var
- **QoS Options Constants**: `QOS_OPTIONS`, `QOS_FLAGS`, `PREEMPT_MODE_VALUES` for autocomplete and validation
- **Account Options Constants**: `ACCOUNT_OPTIONS` for autocomplete and validation
- **QoS Autocomplete**: Tab completion for QoS create/update with flags and preempt mode values
- **Account Autocomplete**: Tab completion for account create/update with filter options and `set` keyword
- **Account Update Modes**: Two update scenarios:
  1. Simple: `modify accounts NAME key=value [...]`
  1. WHERE/SET: `modify accounts key=value [...] set newkey=newvalue [...]`
- **Account Filters**: Filter accounts by field (e.g., `show accounts organization=nvidia`)
- **Profile Fields Refactoring**: Moved `RESOURCE_FIELDS` into resource classes via `get_profile_fields()` method
- **Mock sacctmgr Enhancements**: Support for create, modify, delete commands with flag handling

### Changed

- **Coordinator Update Disabled**: `update` operation is not supported for coordinators
  - Use `create` to add coordinators and `delete` to remove them
  - Running `slurm-cli update coordinators` now shows an error message

### Fixed

- **Dependency compatibility**: Pinned `setuptools<72` to restore `pkg_resources` support required by `fast-autocomplete`
- **Documentation build**: Updated `mkdocstrings` to `^0.29.0` and pinned `griffe<2.0` to fix deprecation warnings from mismatched API versions
- Fixed `resolve_resource_alias()` not actually resolving aliases
- Fixed `Qos.create()`, `Account.create()`, `Node.create()`, `User.create()` missing `verbose` parameter
- Fixed autocomplete registration for `./slurm-cli` invocation

## [0.0.0]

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

## [0.1.0] - 2025-12-15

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
