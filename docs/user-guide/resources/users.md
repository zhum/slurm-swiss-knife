# Users

User association writes accept `TresDecayHalfLife`, for example
`slurm-cli update users name=alice account=science set TresDecayHalfLife=cpu=90 --dry-run`.
See [per-TRES decay configuration](associations.md#configure-per-tres-decay).

Manage Slurm user accounts.

## Show Users

```bash
# Show all users
slurm-cli show users

# Show specific user
slurm-cli show users testuser

# Filter by account
slurm-cli show users defaultaccount=myaccount

# Filter by admin level
slurm-cli show users adminlevel=Admin

# Only active users: those that have a job (any state, any partition)
slurm-cli show users auser

# JSON output
slurm-cli show users --json
```

`auser` uses the jobs slurmctld still knows about (running, pending and recently
finished), so a user whose jobs have all aged out is not active.

The profile field `default_qos` exposes the native numeric `default.qos` ID:

```bash
slurm-cli show users --profile-str='users.columns=name,default_qos'
slurm-cli show users --profile-str='users.template={name} default_qos={default_qos}'
```

It is available in field discovery (`--list-fields users`), completion, tables,
CSV, and templates. Zero remains `0`; absent values on older releases display
as `-`. This does not resolve the ID to a QoS name or add a write option.
Raw JSON is unchanged. See the
[executable demo](../../development/accounting-fields-demo.md).

## Create Users

```bash
# Basic user creation (positional username)
slurm-cli create users newuser account=myaccount defaultaccount=myaccount

# Using name= syntax
slurm-cli create users name=newuser account=myaccount defaultaccount=myaccount

# With additional options
slurm-cli create users newuser \
    account=myaccount \
    defaultaccount=myaccount \
    adminlevel=None \
    partition=batch
```

!!! warning "Account or WCKey Required"
    When creating a user without specifying `account=` or `wckey=`, the command
    will warn that it may fail and prompt for confirmation. Use `--yes` or `--force`
    to skip the confirmation:

    ```bash
    # Will prompt for confirmation
    slurm-cli create users newuser

    # Skip confirmation
    slurm-cli create users newuser --yes
    ```

## Update Users

### Simple Mode (by name)

```bash
# Update admin level
slurm-cli modify users testuser set adminlevel=admin

# Update default account
slurm-cli modify users testuser set defaultaccount=newaccount

# Rename user
slurm-cli modify users olduser set newname=newuser

# Multiple fields
slurm-cli modify users testuser set adminlevel=operator defaultaccount=admin
```

### WHERE/SET Mode (bulk update)

```bash
# Update all users in an account
slurm-cli modify users account=oldaccount set defaultaccount=newaccount

# Update by admin level
slurm-cli modify users adminlevel=None set partition=batch

# Multiple conditions
slurm-cli modify users cluster=main account=test set defaultaccount=prod
```

## Delete Users

```bash
# Delete with confirmation
slurm-cli delete users olduser

# Delete without confirmation
slurm-cli delete users olduser --yes
```

## Available Fields

| Field | Description |
|-------|-------------|
| `name` | Username |
| `administrator_level` | Admin level (None/Admin/Operator) |
| `default.account` | Default account |
| `default.wckey` | Default WCKey |
| `associations` | User associations |

## Filter Aliases

| Alias | Actual Field |
|-------|--------------|
| `user` | `name` |
| `username` | `name` |
| `account` | `default.account` |
| `defaultaccount` | `default.account` |
| `admin` | `administrator_level` |
| `adminlevel` | `administrator_level` |

## Admin Levels

| Level | Description |
|-------|-------------|
| `None` | Regular user |
| `Operator` | Can manage jobs/nodes |
| `Admin` | Full administrative access |

## Update Options

### SET Options

| Option | Description |
|--------|-------------|
| `adminlevel` | Admin level (none/admin/operator) |
| `defaultaccount` | Default account |
| `defaultwckey` | Default WCKey |
| `newname` | Rename user |
| `partition` | Default partition |
| `fairshare` | Fairshare value |

### WHERE Options

| Option | Description |
|--------|-------------|
| `account` | Filter by account |
| `adminlevel` | Filter by admin level |
| `cluster` | Filter by cluster |
| `defaultaccount` | Filter by default account |
| `defaultwckey` | Filter by WCKey |
| `name` | Filter by name |
| `partition` | Filter by partition |

## Examples

### List All Admins

```bash
slurm-cli show users adminlevel=Admin
```

### Export User List

```bash
slurm-cli show users --csv > users.csv
```

### Bulk Update Users

```bash
# Move all users from old account to new
slurm-cli modify users defaultaccount=oldaccount set defaultaccount=newaccount
```

### Create Service User

```bash
slurm-cli create users serviceuser \
    account=service \
    defaultaccount=service \
    adminlevel=None
```

## Related Commands

- [Accounts](accounts.md) - Manage user accounts hierarchy
- [Associations](associations.md) - User-account associations
- [Coordinators](coordinators.md) - Account coordinators

