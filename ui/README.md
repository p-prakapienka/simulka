# Simulka_UI.package: bubbles above Sims' heads (SIM-007, SIM-034, SIM-036, SIM-037, SIM-040, SIM-041)

`Simulka_UI.package` holds one resource: the game's own `ObjectBoundElements` interface movie
(type `0x62ECC59A`, group `0`, instance `0x499F6A94F677B6C7`), with one class changed,
`widgets.ObjectBoundElements.elements.SimBalloon`. In the Mods folder it takes the place of
the game's movie. `tools/build_mod.py` copies it into the player download next to
`Simulka.ts4script`.

**Built for game version 1.130.87.1020.** After a game update that changes this movie, the
package must be rebuilt from the new `UI.package`. Until then it keeps the old movie, so new
things the game shows above Sims could be missing.

## How it works

1. Python (`game.show_bubble`) sends the game's own `AddBalloon` message (the one behind the
   icon balloons above Sims) with `[SIMULKA:S]` (speech) or `[SIMULKA:T]` (thought) + the text
   as the name of its category icon, which the game itself leaves empty.
   The message is built from the `.proto` classes, not with the game's `AddBalloon` class, whose
   required fields change with game updates.
   A speech marker can carry a frame colour, `[SIMULKA:S#A64CC8]`: the colour of the Sim's
   emotion (`game.MOOD_COLORS`). Without one the frame is white.
   `@15` before the `]` is the number of seconds the bubble stays (7 without it).
2. The changed `SimBalloon.HandleAddBalloon` spots the marker and draws our bubble (vector
   shapes and one of the game's own text boxes, see below) inside the balloon element, which the game
   already keeps above the Sim. While it shows, it asks for a fixed size instead of one that
   shrinks with the camera, and skips the game's icon balloons for that Sim. Speech bubbles also ask to be 0.2 m higher,
   because the Sim's head covered the last line.
3. It confirms with `PostServerCommand("simulka.bubble_ack", <sim id>)`. The first balloon of
   any kind after loading also sends `simulka.ui_hello loaded`, and a balloon of ours that
   arrives without its text sends `simulka.ui_hello notext <sim id>`.
4. Without a confirmation within 3 s (or at once after `notext`) the bubble is sent once more, if the
   movie has answered before. If that fails too, the caller's fallback runs. If two are missed and the
   movie hasn't answered at all since the game started, Python stops sending until the next start,
   because the game's own movie would show an empty balloon. Once it has answered, misses don't count. Replies and thoughts always go to the top-right notifications too.

`SimulkaData/errors.log` says what happened, one line each per game start: `our interface file is
loaded`, `confirmed one`, `arrived, but without its text`, or `didn't confirm` followed by a
`bubbles check` line (is our package there, which other mods replace the same movie, game version).

Up to 0.18.1 the text went through `SetSimHeadline` (the line under a Sim's name). In the real
game nothing answered, so that route is gone and `SimHeadline` is the game's own again.

## Never create a text box with `new TextField()`

0.18.3 did, and it crashed the game to the desktop after a few bubbles. The crash file ended in
`LayoutSimulkaBubble`, with the engine looking up a font to measure the text. The game's own
code never creates text boxes. It only uses ones drawn in the movie, which use the game's built-in
fonts. So the bubble makes a `HeadlineBusinessDisplay` (a game class that is just an icon, an arrow and
a multi-line `$TextFont` box, `txtEventName`), hides everything else in it, and uses that box the
way the game does. Ruffle doesn't show this kind of crash.

## Only solid shapes in the panel

0.18.4 drew a see-through panel in several layers, with lines around it. The game's renderer showed
the layers' edges as stripes and stray lines (SIM-040), which Ruffle doesn't. The panel is now solid:
filled boxes on top of each other, without line styles. Only the soft shadow is see-through.

## Rebuilding (on a PC with the game)

The changed `SimBalloon.as` is the game's own code with our additions, so it is **not** in
this public repository. It's kept with the research files (the 0.18.6 version
of the file).

The class can be tried without the game: put it in a copy of the movie with the art removed
and the game calls stubbed, and run that in Ruffle.

1. From a copy of `<game>\Data\Client\UI.package`, extract the GFX resource
   `0x499F6A94F677B6C7` and change its first 3 bytes `GFX` to `FWS`.
2. Decompile `widgets/ObjectBoundElements/elements/SimBalloon.as` from it with JPEXS FFDec
   and apply our additions (the `Simulka*` members and the marker check in
   `HandleAddBalloon`) if the game changed the class.
3. `java -jar ffdec-cli.jar -importScript <in.swf> <out.swf> <folder with scripts/widgets/...>`
   (FFDec can replace existing classes only, not add new ones).
4. `python build_package.py Simulka_UI.package <UI.package copy> 62ECC59A:00000000:499F6A94F677B6C7=<out.swf>`
   writes the package. It converts `FWS` back to `GFX`, compresses with zlib (`0x5A42`), and
   **sets the index size at header byte 44 to `4 + 32 × count`**. With a wrong value there the
   game refuses to start.
5. Built the same way from the same inputs, the package comes out byte-identical. That's a
   good check after rebuilding.

# Simulka_Menu.package: the "Simulka AI" group in the click menu (SIM-057)

Not in this folder: `tools/menu_package.py` makes it during the build, always with the same bytes.
To look at one: `python tools/menu_package.py out.package`.

The game's interface looks a menu category up in its own data, by the id Python sends. So a category
made in Python alone breaks the menu, and one without SimData does too. The package holds two
categories, "Simulka AI" and "Симулька AI", because the name follows the mod's language, not the game's.
Each is tuning + SimData with the same id and the same values. String tables for all 18 languages of
the game hold both names.

`interactions.menu_group` picks the category when the menu is built, and only uses one the game has
loaded. Without the package the options are in the menu one by one, with "Simulka AI: " in front, and
`errors.log` says so once. The ids are in `interactions.GROUPS` too; a test checks that they match.

If a game update adds a column to its `PieMenuCategory` SimData, change the columns and the schema hash in `tools/menu_package.py`.
