"""SLURM config utilities."""

import json
import subprocess
from typing import Any, Optional, Union

import click

from . import features
from .base_resource import BaseSlurmResource
from .features import run_slurm
from .profiles import get_profile_config
from .utils import console


class Config(BaseSlurmResource):
    def __init__(self, name: str, **kwargs: Any):
        self.name = name
        self.kwargs = kwargs

    @classmethod
    def update(cls, name: str, verbose: bool, **kwargs: Any) -> None:
        """Reject configuration editing that cannot apply the requested settings."""
        raise click.ClickException(
            "Configuration editing is not supported. Edit the Slurm configuration "
            "through your site's configuration management, then run slurm-cli reconfigure."
        )

    @staticmethod
    def show_command(style: str) -> list[str]:
        command = ["scontrol", "show", "config"]
        if style == "json" and features.supports([*command, "--json"]):
            command.append("--json")
        return command

    @classmethod
    def show(
        cls,
        data: Union[None, dict] = None,
        style: str = "pretty",
        force_cache_update: bool = False,
        delimiter: str = ";",
        profile: str = "default",
        profile_str: Optional[str] = None,
    ) -> None:
        """Show a config."""
        # Get profile configuration (for future enhancement)
        _, _, _, _, _ = get_profile_config(profile, "config", profile_str)
        try:
            args = cls.show_command(style)
            result = run_slurm(args, check=True, capture_output=True, text=True)
            if not result.stdout:
                return
            if "--json" in args:
                console.print_json(result.stdout)
            elif style == "json":
                data = {
                    key.strip(): value.strip()
                    for line in result.stdout.splitlines()
                    for key, sep, value in [line.partition("=")]
                    if sep
                }
                console.print_json(json.dumps(data))
            else:
                console.print(result.stdout)
        except subprocess.CalledProcessError as e:
            console.print(f"[red]Failed to show config:[/red] {e.stderr or e}")
