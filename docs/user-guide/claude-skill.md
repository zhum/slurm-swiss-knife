# Claude Code Skill

slurm-cli ships a [Claude Code](https://claude.com/claude-code) skill that teaches Claude how to construct correct `slurm-cli` invocations — verbs/resources, filter syntax, output formats, and caching flags — without re-deriving them from source each time.

## Installation

Save the output of `slurm-cli skill` (the same text as [`slurm-cli-skill.md`](https://github.com/zhum/slurm-cli/blob/main/slurm-cli-skill.md)) into your project's or user's skills directory:

```bash
# Project-local (checked into a specific repo)
mkdir -p .claude/skills/slurm-cli
slurm-cli skill > .claude/skills/slurm-cli/SKILL.md

# User-wide (available in every project)
mkdir -p ~/.claude/skills/slurm-cli
slurm-cli skill > ~/.claude/skills/slurm-cli/SKILL.md
```

Claude Code picks up skills automatically from either location — no restart or registration step required.

## Other harnesses

The skill is plain Markdown. Harnesses with skills use the same layout as Claude Code:

```bash
# Gemini CLI
mkdir -p ~/.gemini/skills/slurm-cli
slurm-cli skill > ~/.gemini/skills/slurm-cli/SKILL.md

# Universal location
mkdir -p ~/.agents/skills/slurm-cli
slurm-cli skill > ~/.agents/skills/slurm-cli/SKILL.md
```

Tools without skills can read it as instructions. The leading front matter block (`---`
lines) is harmless; delete it if a tool complains.

| Harness | Command |
|---------|---------|
| Codex CLI and others that read `AGENTS.md` | `slurm-cli skill >> AGENTS.md` |
| GitHub Copilot | `slurm-cli skill >> .github/copilot-instructions.md` |
| Aider | `slurm-cli skill > slurm-cli.md; aider --read slurm-cli.md` |
| Anything else | Paste the output into the system prompt or rules |

File names change between tool versions; check your tool's documentation if one does not load.

## Usage

Once installed, just ask Claude to work with your Slurm cluster in natural language, e.g.:

- "show me all running jobs for user john"
- "drain the gpu partition except nodes reserved for maintenance"
- "list qos entries sorted by priority as json"

Claude will invoke the skill to build the right `slurm-cli` command (correct verb/resource, filter syntax, `not:` exclusions, `--profile`/`--json` flags, and `--force-update` after mutations) instead of guessing.

The same content lives at `.claude/skills/slurm-cli.md` in this repository, so it's already active when working inside this repo with Claude Code.
