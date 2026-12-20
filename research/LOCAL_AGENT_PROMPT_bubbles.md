# Prompt for a local agent: speech bubbles and thought clouds over a Sim's head

Copy everything below the line into Claude Code (or another coding agent) running on a Windows PC that has The Sims 4 installed.

---

## Your task

You're doing a research step for **Simulka AI**, a Sims 4 script mod. The mod lets Sims talk through free AI models. The goal is to find out how the mod can show **its own text in a bubble above a Sim's head**: speech bubbles for replies, and thought clouds for thoughts.

The answer is in the game's own interface files on this PC. Read them, answer the questions below with evidence, and if the answers allow, build a minimal test bubble.

This is research and a prototype only. Don't change anything in the game's install folder. Don't publish anything.

## The project

- Repository: https://github.com/p-prakapienka/simulka (public). The mod's code is in `mod/simulka/`, and the tests run on a stand-in for the game in `tests/`.
- The game runs **Python 3.7**. The mod is a `.ts4script` file (a zip of `.pyc` files) in `Documents\Electronic Arts\The Sims 4\Mods\Simulka\`.
- The mod is for ordinary players: no console, no extra programs. Everything goes through the Sims' click menus.
- Today, replies and thoughts appear as notifications in the top-right corner with the Sim's portrait (`game.notify` in `mod/simulka/game.py`). This must stay as the fallback whenever a bubble can't be shown.
- Dashboard items: SIM-007 (reply in a speech bubble next to the Sim) and SIM-034 (thoughts in a cloud above the head).

## What is already known (don't redo this)

These come from the game's decompiled Python (game version from late 2024 or later):

1. **The game has no built-in way to show free text in a bubble.**
   - Balloons (`balloon/balloon_ops.py`, `AddBalloon`, `Operation.ADD_BALLOON`) only carry an icon, an overlay, a type, a priority, a duration and a view offset. They have no text field.
   - Headlines (`headlines/headline.py`, `DisplayHeadline`) send only a headline type id and a number. Their text is fixed in tuning that ships with the game.
2. **Two game messages do carry free text for a Sim, but neither is known to be a bubble:**
   - `distributor.ops.SetSimHeadline` (`Operation.SET_SIM_HEADLINE`, field `headline`: LocalizedString). It's set through `sim_info.sim_headline = <LocalizedString>`. The game uses it for situation job titles such as "Visitor", probably the line under a Sim's name.
   - `distributor.ops.TriggerUIFlyAway(sim_id, text, keyframeName, spawnPosition)` (`Operation.TRIGGER_UI_FLYAWAY`, protobuf `DistributorOps_pb2.TriggerUIFlyAway`: `sim_id`, `localizedString`, `keyframeName` string, `spawn_position` uint). Nothing in the game's Python uses it. `ui/ui_flyaway_enums.py` lists only `FLYAWAY_LOCATION_ASPIRATION_PANEL_BUTTON = 0`. The valid `keyframeName` values are unknown.
3. **The interface is Scaleform GFx (Flash, ActionScript 3).**
   - Its movies are resources of type `0x62ECC59A` inside `UI.package`, which is probably in `<Sims 4 install>\Data\Client\`. Look for it; don't assume the path.
   - A GFX file is an SWF with a different signature. A header of `GFX` corresponds to `FWS` (uncompressed) and `CFX` to `CWS` (zlib). Swap those three bytes and a Flash decompiler opens it. Verify this on a real file.
4. **Python can run commands in the game client:** `sims4.commands.client_cheat("<command>", connection)`. The game uses it only for things like `ui.loc.set_locale` and `sims.exit2cas`.
5. **A commercial mod (sims4_ai_chat) already shows bubbles over Sims.** From its file names only:
   - it ships one small GFX resource (type `0x62ECC59A`) in its own `.package`;
   - its Python has modules called `flash_bridge`, `flash_bubbles` and `clouds`, and sends messages like "bubble.show".

   **Do not open, decompile, extract or reuse anything from that mod.** Its license forbids it, and we build our own. The game's own files are the source of truth.

## Rules

- **Read-only on the game install.** Copy `UI.package` (and anything else you need) into a work folder such as `C:\simulka-research\` and work only on the copies.
- **Don't commit or publish game files or game code.** Extracted `.gfx`/`.swf` files and decompiled ActionScript belong to EA. Keep them in the local work folder and never push them to GitHub. In your report, quote short excerpts (up to about 30 lines each) only where they're needed as evidence.
- Only our own new code (the prototype, the build script) may go into the repository, on a new branch, and only if the owner asks you to push.
- Don't put API keys, emails or personal details anywhere in the code or the report.
- For tests in the game, back up `Documents\Electronic Arts\The Sims 4\Mods` and `\saves` first, and use a throwaway save.

## Tools

Suggested tools. Use others if they're better, and note versions in the report:

- **JPEXS Free Flash Decompiler (FFDec)**, from https://github.com/jindrapetrik/jpexs-decompiler/releases. Needs Java. Its command-line tool can export scripts, for example `ffdec-cli -export script <outdir> <file.swf>`; check `ffdec-cli -help` for the exact syntax.
- **Reading `.package` (DBPF 2.1) files.**
  - Either use Sims 4 Studio or S4PE, or write a short Python reader.
  - The header starts with `DBPF`. The index entry count is at byte 36, and the index position is at byte 64.
  - Index entries hold type, group, instance (high and low), position, size and uncompressed size.
  - The compression type is either zlib (`0x5A42`) or the internal "refpack" compression (`0xFFFF`). Handle both, or report which one you hit.
- **To build AS3 into SWF:** Apache Flex SDK (https://archive.apache.org/dist/flex/) plus `playerglobal.swc`, or Harman AIR SDK, or FFDec's own AS3 editing. Pick whichever works, and record how you did it so it can be repeated.

## Questions to answer, with evidence

For each answer, give: the movie (resource instance id and its class or file name), the ActionScript class and method, and a short excerpt.

1. **Python → Flash.** How do messages the game's Python sends (protobuf "distributor ops", `DistributorOps_pb2.Operation.*`) reach ActionScript?
   - Find where the UI registers for messages and dispatches them. Search the decompiled AS3 for message ids and names such as `TRIGGER_UI_FLYAWAY`, `SET_SIM_HEADLINE`, `ADD_BALLOON`, `UI_NOTIFICATION_SHOW`, `DISPLAY_HEADLINE`, and for `ExternalInterface.addCallback`, `addEventListener`, "Message", "Dispatcher", "register".
   - Main point: which message can our Python send with **free text**, and can a **new** movie of ours also listen to it? For example, could our movie receive notifications or `SetSimHeadline` messages and pick out ours by a marker?
   - Is there any generic text or string channel from Python to the UI?
2. **Flash → Python.** How does the UI run game commands? Look for `ExternalInterface.call` names and how UI buttons trigger `sims4.commands`. We need this so our movie can ask the Python side for the next line, or report that it has loaded.
3. **Loading.** How does the game decide which movies to load?
   - Is there a list or manifest of movies, or does a parent movie load children by resource key?
   - Can a mod add a **new** GFX resource that gets loaded, or must it **override** an existing one (same type, group and instance)?
   - If overriding: which small, always-loaded, low-risk movie could load our own movie next to it while keeping its original behaviour? What breaks when a game patch updates that movie?
4. **Placing things over a Sim.** How do the game's own overhead elements get a Sim's screen position and follow the camera? These are balloons, headlines, flyaways, the Sim's hover name, and the plumbob if it's UI.
   - Find the ActionScript side: world-to-screen calls, events carrying screen coordinates, per-Sim anchors or "overhead" containers.
   - Can our movie get the position of any Sim by sim id?
5. **The two native text routes.**
   - Where does the UI display `SetSimHeadline` text?
   - What are the valid `keyframeName` values for `TriggerUIFlyAway`, and does a flyaway start at the Sim?
   - If either can show text next to a Sim, that's a simpler fallback.
6. **Text.** Which fonts are available to a movie (`gfxfontlib`)? Do they include Cyrillic (Russian)? Can our movie use them, or must it embed a font?

## Quick experiments in the game (optional, before the prototype)

Add a temporary console command to a local build of the mod, not to the released one. For example, in `mod/simulka/commands.py`:

```python
@sims4.commands.Command("simulka.bubbletest", command_type=sims4.commands.CommandType.Live)
def bubbletest(kind="flyaway", keyframe="", _connection=None):
    from distributor.ops import TriggerUIFlyAway
    from distributor.system import Distributor
    from sims4.localization import LocalizationHelperTuning as L
    import services
    sim = services.get_active_sim()
    text = L.get_raw_text("Sul sul! Привет!")
    if kind == "headline":
        sim.sim_info.sim_headline = text
    else:
        Distributor.instance().add_op(sim, TriggerUIFlyAway(sim.id, text, keyframe, 0))
```

If assigning to a protobuf message field fails, use `CopyFrom`.

To build:
- Run `python tools/build_mod.py --py37 <path to python3.7.exe> --build "bubble test"`.
- It needs a **Python 3.7** interpreter (python.org has 3.7.9 for Windows), because the game loads only 3.7 `.pyc` files. It also needs **pandoc** for the guides.
- The result is `dist\Simulka_v<version>.zip`. Copy its `Simulka` folder into the Mods folder, replacing the installed one. Keep a copy of the original so you can put it back. In the game, open the console (Ctrl+Shift+C) and try `simulka.bubbletest headline`, then `simulka.bubbletest flyaway <keyframe>` with the keyframe names found in question 5. Take screenshots.

## Prototype (only if questions 1–4 have workable answers)

1. Our own minimal GFX movie in our own `.package` (for example `Simulka_UI.package`) that shows a fixed text, "Sul sul! Привет!", in a simple bubble above the **active Sim's** head, following the camera.
2. Then send the text from Python: one call such as `bubble.show(sim_id, text, kind="speech"|"thought")`, with a thought-cloud look for `thought`.
3. If the movie isn't loaded or doesn't answer, the Python side must know and keep using the top-right notification.
4. Keep the package small. Write a build script that turns our AS3 source into the `.package`, so the result is reproducible. Our AS3 source and build script can go into the repo on a branch; game files must not.

## What to hand back

Write everything in `C:\simulka-research\REPORT.md` (and keep the work folder):

1. **Verdict**: can Simulka show its own text above a Sim's head? Which route (new movie, override, native message), how risky, and how likely it is to break on game patches?
2. **Answers to questions 1–6**, with evidence (movie, class, method, short excerpt).
3. **Results of the quick experiments**, with screenshots if you ran them.
4. **Prototype**, if built: what works and what doesn't, how to build it, and how to install it.
5. **Versions**: game version (from the game's main menu or `GameVersion.txt` in the install folder), tool versions, and the paths of the files you used.
6. **Open questions** and the next steps you'd suggest.

Then send the owner `REPORT.md` and the prototype source. Don't include game files.
