# Simulka AI: rules for AI agents

A Sims 4 mod for ordinary players. See `README.md` for the layout and `ui/README.md` for the bubbles.

- **Every change to the mod goes through the `build-task` skill:** implementer, tester, reviewer, in that order. The main conversation is the orchestrator and doesn't write the mod's code itself.
- **A push to `main` publishes a public build.** Don't commit or push what the user hasn't asked for. Changes only to the agent files get `[skip ci]` in the commit message.
- **This repository is public.** No private information, no keys, no game files, no decompiled game code, and nothing from other people's paid mods. The patched `ui/Simulka_UI.package` is a known exception that the owner decides about.
- Our tests run on a stand-in for the game. Say "works in our tests" until someone has seen it in the real game. Known traps: `.agents/game-traps.md`.
- Players see everything in English and Russian, use only the Sims' menus and the phone, and never need a console or extra programs.
- Tasks, findings and decisions live on the project's dashboard, not in this repository.
- Agent files live in `.agents/`: the roles in `agents/`, the skill in `skills/build-task/SKILL.md`. `.claude` is only a link to it, because Claude Code looks there. In a tool that doesn't know these agents by name, read the skill file and start ordinary agents that follow the role files.
