#!/usr/bin/env python3
"""PreToolUse hook (.agents/settings.json) for the task agents. Exit code 2 blocks the call and shows the reason.

  all simulka-* agents   no publishing, no git commands that change history or throw work away
  simulka-tester         also: edits files of this project only inside tests/

The main conversation and other agents are not affected. It stops slips, not a determined program:
a shell command can hide what it does. It lives in settings.json because hooks inside an agent's
own file are skipped in folders nobody has marked as trusted, such as a new cloud container.
"""
import json
import os
import re
import sys

WORD = r"(?:\"[^\"]*\"|'[^']*'|[^\s\"'])+"  # one shell word, quotes included
GIT = r"\bgit\b(?:\s+(?:-[cC]\s+" + WORD + r"|--?[\w-]+(?:=" + WORD + r")?))*\s+"
BLOCKED = [
    (GIT + r"(?:push|commit|merge|rebase|reset|stash|clean|restore|checkout|switch|cherry-pick|revert|tag|am)\b",
     "only the orchestrator changes git history or publishes; to see old code use git show or git archive"),
    (r"\bgh\s+(?:release|pr|workflow|issue|repo)\b", "only the orchestrator works with GitHub"),
    (r"\bgh\s+api\b.*(?:-X|--method|\s-f|\s-F|--field|--raw-field|--input)", "only the orchestrator changes things on GitHub"),
]


def main():
    event = json.load(sys.stdin)
    agent = event.get("agent_type") or ""
    if not agent.startswith("simulka-"):
        return None
    given = event.get("tool_input") or {}
    if event.get("tool_name") == "Bash":
        for pattern, why in BLOCKED:
            if re.search(pattern, given.get("command", ""), re.S):
                return "Blocked: " + why
    elif agent == "simulka-tester":
        path = given.get("file_path") or given.get("notebook_path") or ""
        repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
        full = os.path.realpath(os.path.join(event.get("cwd") or os.getcwd(), path))
        inside = full.startswith(repo + os.sep)
        if inside and not full.startswith(os.path.join(repo, "tests") + os.sep):
            return "Blocked: the tester edits only tests/. Report the problem, and the implementer fixes it"
    return None


if __name__ == "__main__":
    try:
        reason = main()
    except Exception as e:  # a broken guard must not silently let things through
        reason = "Blocked: the guard failed (%s: %s)" % (type(e).__name__, e)
    if reason:
        sys.stderr.write(reason + "\n")
        sys.exit(2)
