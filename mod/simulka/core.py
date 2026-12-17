# Simulka: paths, error log, and name matching. No game imports here.
# Python 3.7 compatible (The Sims 4's Python).
import os
import time

_mod_dir = None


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


def data_dir():
    d = os.path.join(mod_dir(), "SimulkaData")
    if not os.path.isdir(d):
        os.makedirs(d)
    return d


def log_error(text):
    try:
        with open(os.path.join(data_dir(), "errors.log"), "a", encoding="utf-8") as fh:
            from simulka import version
            fh.write("%s [v%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), version.VERSION, text))
    except Exception:
        pass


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
