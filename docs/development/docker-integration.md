# Tests against real Slurm releases

`make integration` builds and tests disposable clusters using the Dockerfile in
`../slurm-docker-testing-cluster`. It runs the CLI against real Slurm clients,
accounting, a controller and one compute node. These tests run inside the
containers with Python 3.9 and unittest, independently of pytest's unit mocks.

Docker Engine, Docker Compose and access to the Docker daemon are required.
Images use `linux/amd64`; other hosts need Docker's architecture emulation.
The first build needs network access and can take several minutes per release.

```console
make install-dev

# Generate configs and inspect build commands without contacting Docker
make integration INTEGRATION_ARGS="--dry-run"

# Build and test the supplied legacy baseline and newer release
make integration

# Select one release, or provide a space-separated matrix
make integration SLURM_VERSIONS="24.05.5 25.11.1 26.11.1"

# Reuse an already-built slurm-docker-cluster:26.11.1 base image
make integration SLURM_VERSIONS=26.11.1 INTEGRATION_ARGS="--skip-slurm-build"
```

The defaults are 24.05.5 and 26.11.1, matching this project's collected releases.
Specify exact `YY.MM.patch` releases. For example, 24.05.5 builds with
`SLURM_TAG=slurm-24-05-5-1` and tags the base image
`slurm-docker-cluster:24.05.5`. The runner checks `scontrol --version` before
starting services, including when reusing images. It then builds a separate
image containing the current CLI source and its declared runtime dependencies.

The sibling checkout is a build input; its files are never rewritten. Each run
keeps a generated `Slurm.Dockerfile` that installs `json-c-devel` and
`libyaml-devel` before compiling Slurm. Without those headers, older builds omit
JSON/YAML serializer plugins even though client help advertises the flags; see
the [upstream serializer troubleshooting guide](https://slurm.schedmd.com/troubleshoot.html).
Each run
creates unique Compose project names, fresh MySQL 8.0 and Munge volumes, and
minimal test configuration. Site Lua submission hooks, existing controller
state, named containers and database volumes are not reused. No host ports are
published. Test jobs and partition changes apply only to the new test clusters.

## Coverage and results

The runner waits for accounting, a responding controller and an idle compute
node before testing:

- Exact release identity and saved native capability discovery.
- JSON views for nodes, partitions, accounts, users, QoS and associations.
- Job submission, a running job, cancellation and completed accounting records.
- Partition creation, update and deletion.
- Optional `drainedtres` and `topoconf` commands and their `show` aliases, or
  explicit rejection when the installed release does not advertise them.
- `getent`, `listjobs` and `liststeps` on the compute node with an active job.

These are interoperability smoke tests, not exhaustive validation of every
field, setter, scheduler configuration or upgrade path. A client advertising a
command does not establish that every server plugin is installed or configured.

Results are written under `.slurm-integration/<timestamp>-<run-id>/`, ignored by
Git. Each release has its own directory containing:

- `plan.json`, `compose.json`, test configs and the client image build context.
- Base/client build logs, startup, test, daemon and cleanup logs.
- `version.txt` and `features.json`.
- `snapshot.json` and bounded representative `samples/` after successful tests,
  collected by the existing standalone Slurm collector. Unsupported probes
  remain explicit statuses in the snapshot.

The top-level `summary.json` records a pass or failure for each release. A failed
release does not prevent testing the remaining releases, and any failure returns
a nonzero exit code. Container-written results are returned to the host user's
ownership. Treat snapshots as local evidence and review samples before sharing.

Containers, networks, test volumes and the generated CLI image are removed after
each release, including test failures. Versioned base images remain cached for
later runs. An interrupted build can also leave Docker build cache.

## Debugging

```console
make integration SLURM_VERSIONS=26.11.1 \
  INTEGRATION_ARGS="--skip-slurm-build --keep --timeout 300"
```

`--keep` preserves this run's containers, volumes and CLI image for inspection.
Use the exact project and image names from that release's `plan.json`:

```console
docker compose --project-name PROJECT --file ARTIFACT_DIR/compose.json logs
docker compose --project-name PROJECT --file ARTIFACT_DIR/compose.json exec slurmctld sh
docker compose --project-name PROJECT --file ARTIFACT_DIR/compose.json down --volumes
docker image rm IMAGE
```

To change input and output locations:

```console
make integration SLURM_VERSIONS=26.11.1 \
  INTEGRATION_ARGS="--cluster-repo /path/to/slurm-docker-testing-cluster --output-dir /tmp/slurm-results"
```

The runner's unit tests need no Docker daemon:

```console
make test PYTEST_ARGS="-q tests/test_docker_integration_runner.py"
```

The [executable planning demo](docker-integration-demo.md) verifies both default
release tags, Compose isolation and the runner's regression tests without Docker.
