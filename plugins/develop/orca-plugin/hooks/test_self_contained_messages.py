#!/usr/bin/env python3
"""Regression test: the UserPromptSubmit hook returns the rule for messages to humans in additionalContext.

Run: python3 plugins/develop/orca-plugin/hooks/test_self_contained_messages.py
"""

import json
import os
import re
import subprocess
import sys
import tempfile

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS_JSON = os.path.join(PLUGIN_ROOT, "hooks", "hooks.json")


def prompt_hooks():
    with open(HOOKS_JSON) as f:
        groups = json.load(f)["hooks"]["UserPromptSubmit"]
    return [hook for group in groups for hook in group["hooks"]]


def prompt_hook():
    return prompt_hooks()[0]


def sentence_count(text):
    return len(re.findall(r"[.?!][\"')\]]*(?:\s|$)", text))


def run(plugin_root):
    return subprocess.run(
        ["sh", "-c", prompt_hook()["command"]],
        input='{"prompt":"x"}',
        capture_output=True,
        text=True,
        env={**os.environ, "CLAUDE_PLUGIN_ROOT": plugin_root},
        timeout=10,
    )


def main():
    failed = 0

    def check(name, ok):
        nonlocal failed
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    check("there is exactly one UserPromptSubmit hook", len(prompt_hooks()) == 1)
    check("the hook type is command", prompt_hook().get("type") == "command")

    proc = run(PLUGIN_ROOT)
    check("exits 0", proc.returncode == 0)
    try:
        top = json.loads(proc.stdout)
    except ValueError:
        top = {}
    check("the only output key is hookSpecificOutput (no decision that blocks)", list(top) == ["hookSpecificOutput"])
    out = top.get("hookSpecificOutput", {})
    check("hookEventName is UserPromptSubmit", out.get("hookEventName") == "UserPromptSubmit")
    context = out.get("additionalContext", "")
    for phrase in ["names that came up earlier", "add a few words on what they are",
                   "decided from the question alone", "what happens with each choice",
                   "AskUserQuestion", "do not repeat", "30 characters or fewer"]:
        check(f"the rule contains \"{phrase}\"", phrase in context)
    for sample, n in [('One. Two.', 2), ('One. Say "done."', 2), ('One. Ask "why?"', 2),
                      ('One (really). Two!', 2), ('See (a) and "b" first.', 1)]:
        check(f"counts {n} sentence(s) in {sample!r}", sentence_count(sample) == n)
    check("the rule is exactly 2 sentences", sentence_count(context) == 2)
    check("timeout is 5 seconds or less", prompt_hook().get("timeout", 60) <= 5)

    broken = run(tempfile.mkdtemp())
    check("a missing rule file does not exit 2 (which would block the prompt)", broken.returncode != 2)

    print(f"\n{'ALL PASS' if not failed else f'{failed} FAILED'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
