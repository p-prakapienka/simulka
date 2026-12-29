# Simulka AI (developer notes)

Russian name: «Симулька AI». Formerly called SimChatter. The name players see is
"Simulka AI"; folders, files and the Python package keep the short name `Simulka`/`simulka`,
so existing installs, settings and memories carry on unchanged.

Self-contained Sims 4 script mod: AI conversations using the player's own free
keys. Order: Gemini, Groq, Z.ai (free GLM Flash; for Russia and Belarus, where Gemini
isn't available), GigaChat (Sber; residents of Russia only), the keyless OVHcloud AI Endpoints free tier (off unless the player turns
it on; 2 requests a minute per model, so it rotates through backup models), local Ollama last.
Nothing to install besides the mod. Player instructions: `docs/INSTALL_EN.md`,
`docs/INSTALL_RU.md` (built into HTML in the download).

## Layout

| Path | What |
|---|---|
| `mod/simulka/interactions.py` | Click-menu options on Sims (built in Python, added via `super_affordances`), in the "Simulka AI" group if `Simulka_Menu.package` is loaded, else one by one |
| `mod/simulka/flows.py` | What each menu option does: text boxes, replies, settings, onboarding |
| `mod/simulka/texts.py` | Interface text, English and Russian |
| `mod/simulka/commands.py` | Cheat-console backup (`chat`, `chat.settings`, `chat.status`, `chat.menu`) |
| `mod/simulka/game.py` | Everything that touches the game API: Sim context, dialogs, timer (game imports inside functions). Memory is kept per save slot; a hook on `PersistenceService.save_game_gen` copies it into whatever slot the game is saved to (Save As, saving over another game, autosave), and slot 0 (the temporary save made for travel) keeps the real slot |
| `mod/simulka/ai.py` | Provider chain + fallback, prompts, reply parsing, memory, summaries |
| `mod/simulka/worker.py` | Runs AI calls on a background thread, hands results back to the game thread |
| `mod/simulka/settings.py` | `Simulka_Settings.txt` (plain text, key = value) |
| `mod/simulka/core.py` | Paths, the error log, and reading and writing files that another program may hold. Player data (`Simulka_Settings.txt`, memory, `errors.log`) lives in `The Sims 4/SimulkaData`, outside Mods, so replacing the mod folder can't erase it; 0.12 and older kept it in `Mods/Simulka` and it is moved on the first start. Memory files that can't be understood are copied to `SimulkaData/damaged` |
| `mod/simulka/web.py` | Small HTTP/1.1 client for all AI requests (game `ssl` if present, else `tls.py`) |
| `mod/simulka/tls.py` | Pure-Python TLS 1.3 client: the game's Python has no `ssl` module. TLS 1.2 (ECDHE + AEAD only) for hosts in `web.TLS12_HOSTS`: Sber's login server |
| `mod/simulka/x509.py` | Certificate checks: host name, dates, chain to a bundled root, CA flags |
| `mod/simulka/crypto.py` | SHA-2, HMAC/HKDF, X25519, P-256/P-384, RSA verify, AES-GCM, ChaCha20-Poly1305 |
| `mod/simulka/cacert.pem` | certifi (Mozilla) root certificates trusted by `x509.py` |
| `mod/simulka/rucacert.pem` | Russian Trusted Root CA, trusted only for the hosts in `web.SBER_HOSTS` (GigaChat) |
| `docs/` | Player guides (Markdown → HTML with pandoc) |
| `tests/` | Fake AI server + fake game modules modelled on the decompiled game code |
| `mod/simulka/migrate.py` | First start after the rename: copies keys and memories from an old `Mods/SimChatter` folder |
| `mod/simulka/version.py` | Version number: raise `VERSION` for every download |
| `tools/menu_package.py` | Makes `Simulka_Menu.package`, the "Simulka AI" group in the click menu, for the download (see `ui/README.md`) |
| `tools/build_mod.py` | Builds `dist/Simulka_v<version>.zip` (player download only) |

Code in `mod/` must stay Python 3.7 compatible (the game's Python); the build checks syntax.

## Build and test

```
python -m unittest discover -s tests -v
python tools/build_mod.py --py37 path/to/python3.7
```

The game only loads `.pyc` files compiled by Python 3.7; it silently skips `.py`
files and bytecode from other versions. The build therefore needs a Python 3.7
interpreter (Windows: `py -3.7`; Linux: build 3.7.17 from python.org source) and
checks the bytecode version of every file it packs.

### On GitHub

Every push runs `.github/workflows/build.yml`: the tests on Python 3.13 and on Python 3.7
(the game's version), then the build. The player download is attached to the run as an
artifact named `Simulka_v<version>_build<run>` (downloading it needs a GitHub login). Pushes to
`main` also publish the zip as a pre-release tagged `build-<run>`, which anyone can download
without a GitHub account while the repository is public:
`https://github.com/p-prakapienka/simulka/releases/download/build-<run>/Simulka_v<version>_build<run>.zip`.
The version label inside the mod reads `<version> (build <run>, <commit>, <date>)`.

## Not verified in the real game yet

* The game's Python has **no `ssl` module** (seen in the game: `No module named '_ssl'`),
  so HTTPS goes through `tls.py`. It is tested against OpenSSL servers (every cipher,
  key exchange and key type it supports, plus wrong host, untrusted CA, non-CA signer,
  expired certificate) and against the real Gemini and Groq endpoints from a Python 3.7
  with `ssl`, `_hashlib` and the built-in SHA modules removed.
* The exact game API calls in `game.py` (all wrapped so a failure only loses that piece of context).
* The click menu: built the way github.com/monjar/sims4-ttrpg-mod documents as working in the
  current game; dialogs follow the game's ui_dialog code and the Sims 4 Community Library.
* The "Simulka AI" group in that menu (`Simulka_Menu.package`): its files match what S4TK writes, but
  nobody has seen it in the game yet.
