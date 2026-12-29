# Traps: things that passed our tests and failed in the real game

The tests run on a stand-in for the game (`tests/fake_game.py`). Most bugs players met got through
because the stand-in was more forgiving than the game. The implementer, the tester and the reviewer
read this list before each task. When a bug is found in the real game, add a line here: what we
assumed, and what is true.

## The game's Python
- Only Python 3.7 `.pyc` files load. Newer syntax or library calls fail, and `.py` files are skipped silently.
- Modules can be missing: there is no `ssl`. Before importing a standard module the mod doesn't use yet, treat it as possibly missing.
- The script is loaded from inside a zip. Read data files the way `x509.py` reads `cacert.pem`, not with paths next to `__file__`.
- Game code may be touched only on the game thread. AI calls run in `worker.py`.

## The game's own API
- Never guess a function's arguments, owner or return value. Find it in the decompiled source and note file and line.
- The decompiled source is older than the players' game. `AddBalloon` had a new required field (`icon_info`) that our copy didn't show, so sending failed. Prefer the lowest stable layer, and log a failure so `errors.log` shows it.
- Alarms need an owner that can be weakly referenced, and somebody must keep the handle. Otherwise the timer is refused or disappears.
- A call that returns without an error may still do nothing (`SetSimHeadline`). If the feature depends on it, there must be an answer back or a fallback.
- Other mods wrap the same functions. Our hooks must survive that, and must be installed once.
- Every menu option needs its own `guid64`. A phone option needs a category from an app that is already in the Sim's phone: an unknown app stops the whole phone from opening.
- An option can be missing on the Sim being played, on babies, on pets, or on Sims not on the lot. Decide each case on purpose.

## Saves and memory
- A new game has no save slot until its first save. Save As changes the slot. Slot 0 is only for travel.
- After moving house, the slot is missing and the household is new. Recognise a game by its Sims.
- Never replace saved notes with empty or older ones. Merge, and keep a spare copy.
- Test the whole path: write, save, load another save, write there, load the first again.

## The interface movie (Scaleform)
- Never `new TextField()`: it crashes the game. Use a text box that is already drawn in the movie.
- Only solid shapes: see-through layers show as stripes in the game.
- Ruffle shows neither problem, so a good picture in Ruffle is not proof.
- An open game window dims what is behind it, bubbles included.

## AI services
- An answer can be empty, cut off, wrapped in code marks, or not JSON. Players must never see raw JSON.
- Expect 429, 503 and 504, a slow answer, and a service that is blocked in the player's country.

## Text and guides
- Each new text exists in English and Russian (`texts.py`), with the same `{placeholders}`, and fits a menu or a button.
- If players must do something new, both guides say so.
