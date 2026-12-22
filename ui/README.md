# Simulka_UI.package: bubbles above Sims' heads (SIM-007, SIM-034)

`Simulka_UI.package` holds one resource: the game's own `ObjectBoundElements` interface movie
(type `0x62ECC59A`, group `0`, instance `0x499F6A94F677B6C7`), with one class changed,
`widgets.ObjectBoundElements.elements.SimHeadline`. In the Mods folder it takes the place of
the game's movie. `tools/build_mod.py` copies it into the player download next to
`Simulka.ts4script`.

**Built for game version 1.130.87.1020.** After a game update that changes this movie, the
package must be rebuilt from the new `UI.package`. Until then it keeps the old movie, so new
things the game shows above Sims could be missing.

## How it works

1. Python (`game.show_bubble`) sets the Sim's headline (`sim_info.sim_headline`, the game's
   `SetSimHeadline` message) to `[SIMULKA:S]` (speech) or `[SIMULKA:T]` (thought) + the text.
2. The changed `SimHeadline.HandleSetSimHeadline` spots the marker, hides the subtitle,
   draws the bubble (a `MovieClip` with a `TextField` in `$TextFont`) and pins it to the Sim
   with the game's `CallGameService("BindDisplayObject", …)` at bone `BALLOON`, at a fixed
   size and in front of walls. After 7 s it calls `UnbindDisplayObject` and removes it.
   Name tags created only for a headline remove themselves after 5 s.
3. It confirms with `PostServerCommand("simulka.bubble_ack", <sim id>)`, the
   `simulka.bubble_ack` command in `commands.py`.
4. Python puts the Sim's previous headline back after 8 s. Without a confirmation within
   1.5 s (no package, a different game version, the Sim isn't here) it puts it back at once,
   and the caller's fallback runs. Replies and thoughts always go to the top-right
   notifications as well.

## Rebuilding (on a PC with the game)

The changed `SimHeadline.as` is the game's own code with our additions, so it is **not** in
this public repository. It's kept with the research files (the 0.18.1 version
of the file; the earlier prototype uses another marker and doesn't work with this Python).

The class can be tried without the game: put it in a copy of the movie with the art removed
and the game calls stubbed, and run that in Ruffle.

1. From a copy of `<game>\Data\Client\UI.package`, extract the GFX resource
   `0x499F6A94F677B6C7` and change its first 3 bytes `GFX` to `FWS`.
2. Decompile `widgets/ObjectBoundElements/elements/SimHeadline.as` from it with JPEXS FFDec
   and apply our additions (the `Simulka*` members and the marker check in
   `HandleSetSimHeadline`) if the game changed the class.
3. `java -jar ffdec-cli.jar -importScript <in.swf> <out.swf> <folder with scripts/widgets/...>`
   (FFDec can replace existing classes only, not add new ones).
4. `python build_package.py Simulka_UI.package <UI.package copy> 62ECC59A:00000000:499F6A94F677B6C7=<out.swf>`
   writes the package. It converts `FWS` back to `GFX`, compresses with zlib (`0x5A42`), and
   **sets the index size at header byte 44 to `4 + 32 × count`**. With a wrong value there the
   game refuses to start.
5. Built the same way from the same inputs, the package comes out byte-identical. That's a
   good check after rebuilding.
