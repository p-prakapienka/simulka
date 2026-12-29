# Simulka settings: a plain text file players edit in Notepad / TextEdit.
# Python 3.7 compatible (The Sims 4's Python).
import os
import threading

from simulka import core

FILE_NAME = "Simulka_Settings.txt"

DEFAULTS = {
    "gemini_key": "",
    "groq_key": "",
    "zai_key": "",
    "gigachat_key": "",
    "use_free_server": "no",
    "language": "English",
    "thoughts": "sometimes",
    "bubble_seconds": "7",
    "use_ollama": "yes",
    "gemini_model": "gemini-3.1-flash-lite",
    "groq_model": "openai/gpt-oss-20b",
    "ollama_model": "gemma4:e4b",
    "zai_model": "glm-4.7-flash",
    "gigachat_model": "GigaChat-3-Ultra",
    "gigachat_backup_models": "GigaChat-2-Max, GigaChat-2-Pro, GigaChat-2",
    "free_model": "gpt-oss-120b",
    "free_backup_models": "Mistral-Small-3.2-24B-Instruct-2506, gpt-oss-20b",
    # Advanced; normally not in the file.
    "gemini_url": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq_url": "https://api.groq.com/openai/v1",
    "ollama_url": "http://localhost:11434/v1",
    "zai_url": "https://api.z.ai/api/paas/v4",
    "gigachat_url": "https://api.giga.chat/v1",
    "gigachat_login_url": "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
    "free_url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1",
    "memory_lines": "30",
}

# Model names that a version of the mod wrote into the player's file: they aren't the player's choice,
# so the default above is used instead (SIM-051). When a default changes, add the old one here; never
# remove any.
OLD_MODELS = {
    "gemini_model": (),
    "groq_model": (),
    "ollama_model": (),
    "zai_model": (),
    "gigachat_model": (),
    "free_model": (),
}

TEMPLATE = """# ================================================================
#  Simulka AI settings
# ================================================================
#  Easiest: in the game, click your Sim > Simulka AI > Settings.
#  Or paste your key here right after the = sign, on the same line,
#  and save the file. Changes apply to the next conversation.
#  Keep this file private: your keys are like passwords.
# ================================================================

# Google Gemini key (free, main). Get it here:
#   https://aistudio.google.com/apikey
gemini_key = {gemini_key}

# Groq key (free, optional backup when Gemini's daily limit runs out):
#   https://console.groq.com/keys
groq_key = {groq_key}

# Z.ai key (free; works where Gemini doesn't, e.g. Russia and Belarus):
#   https://z.ai/manage-apikey/apikey-list
zai_key = {zai_key}

# GigaChat key from Sber (free; only for residents of Russia, needs a Sber ID):
#   https://developers.sber.ru/studio
gigachat_key = {gigachat_key}

# Free server without any key (OVHcloud, Europe; a few messages a minute).
# yes = use it, no = don't
use_free_server = {use_free_server}

# Language your Sims speak, e.g. English, Russian, Polish, Spanish
language = {language}

# Sims' thoughts in the top-right corner, by themselves:
# off, sometimes (about every 15 minutes of play), often (about every 6 minutes)
thoughts = {thoughts}

# How many seconds the bubbles above Sims' heads stay (3 to 60):
bubble_seconds = {bubble_seconds}

# Offline backup on your own PC with Ollama (optional, see the guide).
# yes = use it if Ollama is installed, no = never use it
use_ollama = {use_ollama}

# Advanced: AI model names. Simulka picks them itself, also after updates.
# To choose another one, remove the # before its line and change the name after the = sign.
{ollama_model}
{gemini_model}
{groq_model}
{zai_model}
{gigachat_model}
{free_model}
"""


def path():
    """Documents/Electronic Arts/The Sims 4/SimulkaData/Simulka_Settings.txt (see core.data_dir)."""
    return os.path.join(core.data_dir(), FILE_NAME)


def parse(text):
    values = {}
    for raw in text.splitlines():
        line = raw.strip().lstrip("﻿")
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().lower()
        value = value.strip().strip('"').strip("'").strip()
        # Smart quotes from TextEdit / Word
        value = value.strip("“”‘’").strip()
        values[key] = value
    return values


def _decode(raw):
    """The file's text, however Notepad saved it. The game's Python may lack some codecs; keys are
    plain ASCII, so they are read in any case."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):        # Notepad's "Unicode"
        try:
            return raw.decode("utf-16", "replace")
        except LookupError:
            raw = raw[2:]
    raw = raw.replace(b"\x00", b"")
    # "mbcs" is this PC's own "ANSI" (Windows only)
    for codec, errors in (("utf-8", "strict"), ("mbcs", "strict"), ("cp1251", "replace")):
        try:
            return raw.decode(codec, errors)
        except (LookupError, ValueError):
            pass
    # Russian "ANSI" by hand
    return "".join(chr(b) if b < 0x80 else chr(b + 0x350) if b >= 0xc0 else "?" for b in raw)


_lock = threading.RLock()
_last_read = {}     # path -> the values read last, used while the file can't be opened
_trouble = set()    # paths with a problem that is already in the log


def _with_defaults(data):
    """All settings. A model name only counts if the player chose it (SIM-051)."""
    values = dict(DEFAULTS, **data)
    for k, old in OLD_MODELS.items():
        if not values[k] or values[k] in old:
            values[k] = DEFAULTS[k]
    return values


def _read(p, wait=True):
    return _with_defaults(parse(_decode(core.read_bytes(p, wait))))


def _write(data, wait=True):
    values = _with_defaults(data)
    models = {k: "%s%s = %s" % ("# " if values[k] == DEFAULTS[k] else "", k, values[k]) for k in OLD_MODELS}
    text = TEMPLATE.format(**dict(values, **models))
    # Keep any other settings the player added (advanced ones aren't in the template).
    extra = [k for k in sorted(values) if "{%s}" % k not in TEMPLATE
             and (k not in DEFAULTS or values[k] != DEFAULTS[k])]
    if extra:
        text += "\n# Other settings\n" + "".join("%s = %s\n" % (k, values[k]) for k in extra)
    core.write_text(path(), text, wait)
    _last_read[path()] = values


def load():
    """Read the settings file, creating it with defaults if it's missing. Called for every text,
    so while there's a problem with the file it neither waits nor logs again."""
    with _lock:
        p = path()
        wait = p not in _trouble
        try:
            try:
                data = _read(p, wait)
            except FileNotFoundError:
                data = dict(DEFAULTS)
                _last_read.pop(p, None)
                _write(data, wait)
            _last_read[p] = dict(data)
            _trouble.discard(p)
            return data
        except Exception as e:
            if wait:
                # not %r of the error: that can hold the whole text, keys included
                core.log_error("could not read or create the settings: %s: %s" % (type(e).__name__, e))
            _trouble.add(p)
            return dict(_last_read.get(p) or DEFAULTS)


def save(data):
    """False if the file couldn't be written; it is unchanged then."""
    with _lock:
        try:
            _write(data)
            return True
        except Exception as e:
            core.log_error("could not write settings: %s: %s" % (type(e).__name__, e))
            return False


def set_value(key, value):
    """False if it couldn't be saved. A file that can't be read is never written over."""
    with _lock:
        try:
            data = _read(path())
        except FileNotFoundError:
            data = dict(DEFAULTS)
        except Exception as e:
            core.log_error("setting %s not saved, could not read the settings: %s: %s" % (key, type(e).__name__, e))
            return False
        data[key] = value
        return save(data)


def is_yes(value):
    return str(value).strip().lower() in ("yes", "y", "true", "1", "on", "da", "да")


def key_looks_set(value):
    v = (value or "").strip()
    return len(v) > 10 and " " not in v
