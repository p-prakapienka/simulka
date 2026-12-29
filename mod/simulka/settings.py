# Simulka settings: a plain text file players edit in Notepad / TextEdit.
# Python 3.7 compatible (The Sims 4's Python).
import os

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

TEMPLATE = """# ================================================================
#  Simulka AI settings
# ================================================================
#  Easiest: in the game, click your Sim > Simulka AI: Settings.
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
ollama_model = {ollama_model}

# Advanced: AI model names. Leave these alone unless the guide says otherwise.
gemini_model = {gemini_model}
groq_model = {groq_model}
zai_model = {zai_model}
gigachat_model = {gigachat_model}
free_model = {free_model}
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


def load():
    """Read the settings file, creating it with defaults if it's missing."""
    data = dict(DEFAULTS)
    p = path()
    if not os.path.exists(p):
        save(data)
        return data
    try:
        with open(p, "r", encoding="utf-8-sig") as fh:
            data.update(parse(fh.read()))
    except Exception as e:
        core.log_error("could not read settings: %r" % (e,))
    return data


def save(data):
    values = dict(DEFAULTS)
    values.update(data)
    text = TEMPLATE.format(**values)
    # Keep any other settings the player added (advanced ones aren't in the template).
    extra = [k for k in sorted(values) if "{%s}" % k not in TEMPLATE
             and (k not in DEFAULTS or values[k] != DEFAULTS[k])]
    if extra:
        text += "\n# Other settings\n" + "".join("%s = %s\n" % (k, values[k]) for k in extra)
    try:
        with open(path(), "w", encoding="utf-8") as fh:
            fh.write(text)
    except Exception as e:
        core.log_error("could not write settings: %r" % (e,))


def set_value(key, value):
    data = load()
    data[key] = value
    save(data)
    return data


def is_yes(value):
    return str(value).strip().lower() in ("yes", "y", "true", "1", "on", "da", "да")


def key_looks_set(value):
    v = (value or "").strip()
    return len(v) > 10 and " " not in v
