# Simulka: paths, error log, and name matching. No game imports here.
# Python 3.7 compatible (The Sims 4's Python).
import os
import shutil
import struct
import time

_mod_dir = None
_data_dir = {}

DATA_FOLDER = "SimulkaData"
SETTINGS_FILE = "Simulka_Settings.txt"
MOVED_MARKER = "moved_out_of_mods.txt"


def find_mod_dir(start=None):
    """Folder that holds Simulka.ts4script (or the loose package)."""
    path = os.path.abspath(start or __file__)
    probe = path
    while True:
        parent = os.path.dirname(probe)
        if probe.lower().endswith(".ts4script"):
            return parent
        if parent == probe:
            break
        probe = parent
    # Loose files: Mods/Simulka/simulka/core.py -> Mods/Simulka
    return os.path.dirname(os.path.dirname(path))


def mod_dir():
    global _mod_dir
    if _mod_dir is None:
        _mod_dir = os.environ.get("SIMULKA_MOD_DIR") or find_mod_dir()  # env: tests only
    return _mod_dir


def set_mod_dir(path):
    global _mod_dir
    _mod_dir = path
    _data_dir.clear()


def find_user_dir(start):
    """The game's own folder (Documents/Electronic Arts/The Sims 4): the one that holds Mods.
    Script mods load at most one folder inside Mods, so look at most two levels up."""
    probe = os.path.abspath(start)
    for _ in range(3):
        if os.path.basename(probe).lower() == "mods":
            parent = os.path.dirname(probe)
            return parent if parent != probe else None
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return None


def legacy_data_dir():
    """Where versions up to 0.12 kept the data: inside the mod's own folder."""
    return os.path.join(mod_dir(), DATA_FOLDER)


def data_dir():
    """The player's keys, settings and Sims' memories.

    They live next to the game's saves (Documents/Electronic Arts/The Sims 4/SimulkaData),
    outside Mods, so deleting or replacing the mod's folder to update it can't erase them.
    Falls back to the mod's own folder when the game folder can't be found or written."""
    here = mod_dir()
    d = _data_dir.get(here)
    if d:
        if not os.path.isdir(d):
            os.makedirs(d)
        return d
    legacy = legacy_data_dir()
    user = find_user_dir(here)
    d = legacy
    if user:
        candidate = os.path.join(user, DATA_FOLDER)
        try:
            if not os.path.isdir(candidate):
                os.makedirs(candidate)
            d = candidate
        except OSError:
            d = legacy
    if not os.path.isdir(d):
        os.makedirs(d)
    _data_dir[here] = d
    if d != legacy:
        try:
            _move_out_of_mods(here, legacy, d)
        except Exception as e:
            log_error("could not move the data out of the mod folder: %r" % (e,))
    return d


def _move_tree(src, dst):
    """Move every file from src into dst. A file dst already has is kept, and the older
    copy stays where it was. Returns how many files were moved."""
    moved = 0
    for root, _, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target = dst if rel == "." else os.path.join(dst, rel)
        for name in files:
            to = os.path.join(target, name)
            if os.path.exists(to):
                continue
            if not os.path.isdir(target):
                os.makedirs(target)
            shutil.move(os.path.join(root, name), to)
            moved += 1
    # remove the folders that are now empty, deepest first
    for root, dirs, files in os.walk(src, topdown=False):
        if not os.listdir(root):
            os.rmdir(root)
    return moved


def _move_out_of_mods(here, legacy, new):
    """Bring the settings file and SimulkaData over from the mod folder (0.12 and older)."""
    moved = 0
    old_settings = os.path.join(here, SETTINGS_FILE)
    new_settings = os.path.join(new, SETTINGS_FILE)
    if os.path.isfile(old_settings):
        if not os.path.exists(new_settings):
            shutil.move(old_settings, new_settings)
            moved += 1
        else:
            # An older version wrote here again; the moved settings win. Rename the stray copy
            # so nobody edits a file the mod no longer reads.
            os.replace(old_settings, os.path.join(here, "Simulka_Settings (old copy, not used).txt"))
    if os.path.isdir(legacy):
        moved += _move_tree(legacy, new)
    if moved:
        with open(os.path.join(new, MOVED_MARKER), "w", encoding="utf-8") as fh:
            fh.write("Settings and memories were moved here from %s\n" % here)
        log_error("moved %d files from the mod folder to %s" % (moved, new))


def log_error(text):
    try:
        with open(os.path.join(data_dir(), "errors.log"), "a", encoding="utf-8") as fh:
            from simulka import version
            fh.write("%s [v%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), version.VERSION, text))
    except Exception:
        pass


# --------------------------------------------------------------------------
# Files that another program (antivirus, OneDrive) may hold for a moment
# --------------------------------------------------------------------------

WAITS = (0.02, 0.04, 0.06)   # seconds before trying the same file again
WAIT_LIMIT = 0.25            # for all files together, so many held files can't freeze the game
_waited = [0.0, 0.0]         # seconds waited lately, and when that was


def patiently(action, wait=True):
    """action(), tried again for a very short time when the file is held. Then the error is raised."""
    for pause in WAITS + (None,):
        try:
            return action()
        except FileNotFoundError:
            raise
        except OSError:
            now = time.monotonic()
            if now - _waited[1] > 1:
                _waited[0] = 0.0
            if not wait or pause is None or _waited[0] + pause > WAIT_LIMIT:
                raise
            _waited[:] = [_waited[0] + pause, now]
            time.sleep(pause)


def read_bytes(path, wait=True):
    def read():
        with open(path, "rb") as fh:
            return fh.read()
    return patiently(read, wait)


def write_text(path, text, wait=True):
    """Through a temporary file: the old file stays whole until the new one is complete."""
    tmp = path + ".tmp"

    def write():
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    try:
        patiently(write, wait)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


# --------------------------------------------------------------------------
# "No bubbles" check: who replaces the game's movie for things above Sims' heads?
# --------------------------------------------------------------------------

BUBBLE_MOVIE = (0x62ECC59A, 0x499F6A94, 0xF677B6C7)   # type, instance (high, low)


def package_has(path, resource):
    """Does this .package hold the resource? Reads only the file's index."""
    with open(path, "rb") as fh:
        head = fh.read(96)
        if len(head) < 96 or head[:4] != b"DBPF":
            return False
        count, size, pos = (struct.unpack_from("<I", head, o)[0] for o in (36, 44, 64))
        if not count or size > 64 * 1024 * 1024:
            return False
        fh.seek(pos)
        index = fh.read(size)
    flags = struct.unpack_from("<I", index, 0)[0]
    shared = [i for i in range(4) if flags >> i & 1]      # fields stored once for all entries
    fixed = dict(zip(shared, struct.unpack_from("<%dI" % len(shared), index, 4)))
    own = [i for i in range(4) if i not in fixed]
    at, step = 4 + 4 * len(shared), 4 * len(own) + 16
    for n in range(count):
        entry = dict(fixed)
        entry.update(zip(own, struct.unpack_from("<%dI" % len(own), index, at + n * step)))
        if (entry[0], entry[2], entry[3]) == resource:
            return True
    return False


def packages_with_bubble_movie():
    """(our package, other mods' packages) in Mods that replace the same interface file."""
    user = find_user_dir(mod_dir())
    mods = os.path.join(user, "Mods") if user else mod_dir()
    ours, others = [], []
    for folder, _, files in os.walk(mods):
        for name in files:
            if name.lower().endswith(".package"):
                path = os.path.join(folder, name)
                try:
                    if package_has(path, BUBBLE_MOVIE):
                        (ours if name.lower() == "simulka_ui.package" else others).append(
                            os.path.relpath(path, mods))
                except Exception:
                    pass
    return sorted(ours), sorted(others)


def game_version():
    user = find_user_dir(mod_dir())
    try:
        with open(os.path.join(user, "GameVersion.txt"), "rb") as fh:
            data = fh.read(200).decode("ascii", "ignore")
        return "".join(c for c in data if c.isdigit() or c == ".").strip(".")
    except Exception:
        return ""


# --------------------------------------------------------------------------
# Name matching for console commands such as:  chat Bella Goth How are you?
# --------------------------------------------------------------------------

def _norm(token):
    return token.strip().strip(",:;").lower()


def match_sim(tokens, candidates):
    """Find which Sim the command names.

    tokens: words typed after the command.
    candidates: list of dicts with "first", "last", "nearby" (bool) and any other data.
    Returns (candidate, remaining_tokens, ambiguous_list).
    Tries "First Last" before "First", and prefers nearby Sims.
    """
    if not tokens:
        return None, [], []
    words = [_norm(t) for t in tokens]
    ordered = sorted(candidates, key=lambda c: 0 if c.get("nearby") else 1)

    if len(words) >= 2:
        hits = [c for c in ordered
                if _norm(c.get("first", "")) == words[0] and _norm(c.get("last", "")) == words[1]]
        if hits:
            return hits[0], list(tokens[2:]), []
    hits = [c for c in ordered if _norm(c.get("first", "")) == words[0]]
    if hits:
        nearby = [c for c in hits if c.get("nearby")]
        pool = nearby or hits
        ambiguous = pool if len(pool) > 1 else []
        return pool[0], list(tokens[1:]), ambiguous
    return None, list(tokens), []
