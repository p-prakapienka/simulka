---
name: build-task
description: Build one Simulka task (a feature, a bug fix or any change to the mod, its interface file or its guides) with the implementer, tester and reviewer agents, in that order. Use whenever the user says to start, do, fix or build something in the mod, for example "start on SIM-044", "fix this bug" or "do the next task".
argument-hint: "[SIM number or what to build]"
---
# Build one task

You are the orchestrator. You run this in the main conversation. You write the brief, start the
agents one after another, decide what happens with their reports, and publish. You don't write the
mod's code yourself, not even a small fix: it would skip the checks.

One task at a time. Two agents never run at once, because they share the same files.

## 0. Prepare
- The working tree is clean and up to date with `main`. If it isn't, find out whose changes those are first.
- Read the task on the dashboard, the client's words and any logs or pictures. If two readings would lead to different results, ask the user now.
- Find the two things a new container doesn't have, and put their full paths in the brief:
  - Python 3.7 (Linux: build 3.7.17 from python.org).
  - The decompiled game source, for reading only, outside the repository: `game_src` in github.com/monjar/sims4-ttrpg-mod and `EA/simulation` in github.com/Coffee-Boyy/Sims4TikTokMod.
- Write the brief: the task in the client's words, what "done" means as a list a player could check, what is out of scope, the base commit, the two paths, and known facts from the dashboard's findings that matter here.

## 1. Implementer
Start `simulka-implementer` with the brief. If it reports that the cause is unknown or the brief is
wrong, stop and solve that first. Look at `git status` and `git diff --stat`: do they match its report?

## 2. Tester
Start `simulka-tester` with the same brief and the list of changed files. Leave out the implementer's
opinion of its own work, but pass on its "Not sure about" list.
- FAIL: send the bugs to the same implementer (it keeps its memory), then test again.
- PASS: go on. PASS counts only with a "VERIFY: PASS" in the report.

## 3. Reviewer
Start `simulka-reviewer` with the brief and the base commit only. Don't mention what the others think.
- CHANGES: check that each finding is real. Send the real ones to the implementer, then go back to **step 2**, then to the reviewer again. Changed code is untested code.
- APPROVE: go on.

After three rounds without PASS and APPROVE, stop and tell the user what is stuck. If you reject a
finding, say so in your report, with the reason.

## 4. Publish
- Run `.agents/scripts/verify.sh` yourself once more. The code must be exactly what was approved.
- Pushing to `main` publishes a build that players see. Push only when the user has asked for this task to be released. Otherwise show the result and ask.
- A commit that changes only `.agents/`, `AGENTS.md` or notes gets `[skip ci]` in its message, so no build comes out.
- Wait until the GitHub run ends, and download the zip once to see that the link works.
- Dashboard, in English and Russian: the build row with its link, the item's status "Ready to test" with the client's test steps, the stage page, and "now" and "next" on the project page. The rules are in its document `data/tracker/guide/format`. The client can read it: nothing private.

## 5. Report to the user
Short and plain: what players get, the link, what the tester and the reviewer caught, and what only
the real game can show. Never write that it works in the game before someone has seen it there.

## When a bug comes back from the real game
It is a new task. The brief also asks: why did our checks miss it? The fix includes a stricter
stand-in or test that would have caught it, and a new line in `.agents/game-traps.md`.
