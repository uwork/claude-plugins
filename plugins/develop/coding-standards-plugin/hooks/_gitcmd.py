#!/usr/bin/env python3
"""Shared utilities, not a hook. Several hooks reuse the git/gh command parsing and the record of a denied state.

Not registered in hooks.json. It has no unit tests of its own; the end-to-end tests
of each hook that imports it (test_check_*.py) cover regressions.
"""

import os
import shlex
import subprocess
import sys

PUNCTUATION = set("();|&\n")


def git(args, cwd):
    """Return git's stdout. Return None only when git cannot run or fails.

    A hook must not stop work where git is missing or the directory is not a git repository,
    so this degrades to "nothing to judge" instead of raising (permanent, since this is a process boundary).
    The degradation is logged to stderr (the debug log).
    """
    try:
        proc = subprocess.run(
            ["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError) as error:
        print(f"cannot run git {' '.join(args)}: {error}", file=sys.stderr)
        return None
    if proc.returncode != 0:
        print(f"git {' '.join(args)} failed (exit {proc.returncode}): {proc.stderr.strip()}",
              file=sys.stderr)
        return None
    return proc.stdout


def parse_segments(command):
    """Split a command into segments at separators. Return None only when it cannot be split.

    shlex.split turns newlines into spaces, and splits at `;` `&&` only when they are separate tokens,
    so later commands are lost. punctuation_chars tokenizes the operators (a newline inside quotes stays in one token).

    A failure here leaves nothing to check, so this degrades to skipping the check
    (permanent, since this is a process boundary). The degradation is logged to stderr.
    """
    lexer = shlex.shlex(command, posix=True, punctuation_chars="();|&\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError as error:
        print(f"cannot split the command, skipping the check: {error}", file=sys.stderr)
        return None

    segments = []
    current = []
    for token in tokens:
        if token and all(ch in PUNCTUATION for ch in token):
            if current:
                segments.append(current)
            current = []
        else:
            current.append(token)
    if current:
        segments.append(current)
    return segments


def find_git_subcommand(segments, name):
    """Return the arguments of `git <name> ...`, or None if there is none.

    Global options can come first, as in `git -c key=val commit`, so the subcommand
    is not at a fixed position; look for it as the first non-option argument.
    """
    for seg in segments:
        if not seg or os.path.basename(seg[0]) != "git":
            continue
        index = subcommand_index(seg)
        if index is not None and seg[index] == name:
            return seg[index + 1:]
    return None


def subcommand_index(seg):
    """Return the index of the `git` / `gh` subcommand, or None if there is none.

    Skips global options, including those that take a value (`-c key=val` / `-C dir` / `--repo x`).
    """
    takes_value = {"-c", "-C", "--exec-path", "--git-dir", "--work-tree", "--namespace",
                   "--repo", "-R", "--hostname"}
    i = 1
    while i < len(seg):
        token = seg[i]
        if not token.startswith("-"):
            return i
        if token in takes_value:
            i += 2
            continue
        i += 1
    return None


def retried_after_denial(root, hook, base):
    """Return True if this is a rerun in the same state that was denied (the base and HEAD).

    In a different state, record the current state and return False; the caller then denies.
    The record lives inside `.git`, so it shows up in neither the working tree nor a commit.
    """
    state = git(["rev-parse", base, "HEAD"], root)
    path = git(["rev-parse", "--git-path", f"coding-standards/{hook}-denied"], root)
    if not state or not path:
        return False
    path = os.path.join(root, path.strip())
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == state:
                return True
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(state)
    return False
