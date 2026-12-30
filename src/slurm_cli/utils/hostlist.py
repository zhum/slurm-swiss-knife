"""Expand Slurm hostlists without requiring installed Slurm clients."""

import re
from typing import List

import click


def expand_hostlist(pattern: str) -> List[str]:
    """Preserve order and zero padding across comma lists and bracket groups."""
    segments = []
    start = 0
    depth = 0
    for index, char in enumerate(pattern):
        if char == "[":
            if depth:
                raise click.BadParameter(f"Invalid Slurm hostlist: {pattern}")
            depth = 1
        elif char == "]":
            if not depth:
                raise click.BadParameter(f"Invalid Slurm hostlist: {pattern}")
            depth = 0
        elif char == "," and not depth:
            segments.append(pattern[start:index])
            start = index + 1
    if depth:
        raise click.BadParameter(f"Invalid Slurm hostlist: {pattern}")
    segments.append(pattern[start:])

    nodes = []
    for segment in segments:
        segment = segment.strip()
        if not segment:
            continue
        if "[" not in segment:
            nodes.append(segment)
            continue
        match = re.fullmatch(r"([^\[\]]*)\[([^\[\]]+)\](.*)", segment)
        if not match:
            raise click.BadParameter(f"Invalid Slurm hostlist: {pattern}")
        prefix, ranges, suffix = match.groups()
        tails = expand_hostlist(suffix) if suffix else [""]
        for part in ranges.split(","):
            bounds = re.fullmatch(r"([0-9]+)(?:-([0-9]+))?", part)
            if not bounds:
                raise click.BadParameter(f"Invalid Slurm hostlist: {pattern}")
            first, last = bounds.groups()
            lower, upper = int(first), int(last or first)
            if lower > upper:
                raise click.BadParameter(f"Invalid Slurm hostlist: {pattern}")
            for number in range(lower, upper + 1):
                nodes.extend(
                    f"{prefix}{str(number).zfill(len(first))}{tail}" for tail in tails
                )
    return nodes
