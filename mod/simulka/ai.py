# Simulka: talking to the AI (Gemini, then Groq, then Ollama), prompts and memory.
# Runs inside the game, in a background thread. Must not touch any game objects.
# Python 3.7 compatible (The Sims 4's Python).
import json
import os
import re
import shutil
import threading
import time

from simulka import core, settings, texts

MOODS = ["happy", "flirty", "confident", "playful", "energized", "focused",
         "inspired", "fine", "bored", "sad", "angry", "tense",
         "embarrassed", "uncomfortable", "dazed", "scared"]
ACTIONS = ["none", "hug", "kiss", "high_five", "laugh", "cry", "slap",
           "walk_away", "dance", "shrug"]

STYLE_PROMPTS = {
    "talk": "{actor} says something to {target}.",
    "joke": "{actor} tells {target} a joke that fits {actor}'s personality.",
    "flirt": "{actor} flirts with {target}.",
    "compliment": "{actor} pays {target} a compliment.",
    "deep": "{actor} starts a deep, personal conversation with {target}.",
    "gossip": "{actor} gossips to {target} about someone they both might know.",
    "argue": "{actor} picks an argument with {target} about something petty.",
    "comfort": "{actor} tries to comfort {target}.",
    "ask": "{actor} asks {target} how their day is going.",
    "weather": "{actor} makes small talk with {target} about the weather and the season.",
    "interests": "{actor} talks with {target} about their interests and what they are into lately.",
    "hobbies": "{actor} asks {target} about their hobbies.",
    "dreams": "{actor} asks {target} what they dream about in life.",
}

_lock = threading.RLock()


# --------------------------------------------------------------------------
# Internet access from inside the game
# --------------------------------------------------------------------------

def capabilities():
    """What this game's Python can do, for the connection check."""
    report = {}
    try:
        import socket  # noqa: F401
        from simulka import web  # noqa: F401
        report["web"] = "ok"
    except Exception as e:
        report["web"] = "missing (%s)" % e
    try:
        from simulka import web
        method, err = web.secure_method()
        report["secure"] = "ok" if method else "missing (%s)" % err
        report["secure_method"] = method or ""
    except Exception as e:
        report["secure"] = "missing (%s: %s)" % (type(e).__name__, e)
        report["secure_method"] = ""
    try:
        import threading as _t  # noqa: F401
        report["background"] = "ok"
    except Exception as e:
        report["background"] = "missing (%s)" % e
    return report


class ProviderError(Exception):
    def __init__(self, message, status=None, retry_after=None, body="", refused=False, empty=False):
        Exception.__init__(self, message)
        self.empty = empty         # it answered, but without any words: worth asking again
        self.refused = refused     # the service won't talk about this topic; it works otherwise
        self.status = status
        self.retry_after = retry_after
        self.body = body


def _http_json(url, payload, headers, timeout):
    return _post(url, json.dumps(payload).encode("utf-8"), headers, timeout)


def _post(url, data, headers, timeout):
    from simulka import web
    all_headers = {"Content-Type": "application/json"}
    all_headers.update(headers)
    try:
        status, resp_headers, body = web.request("POST", url, data, all_headers, timeout=timeout)
    except web.WebError as e:
        raise ProviderError("connection failed: %s" % e)
    if status >= 400:
        retry_after = None
        try:
            ra = resp_headers.get("retry-after")
            retry_after = float(ra) if ra else None
        except (TypeError, ValueError):
            pass
        raise ProviderError("HTTP %s" % status, status=status, retry_after=retry_after,
                            body=body[:2000].decode("utf-8", "replace"))
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError as e:
        raise ProviderError("bad answer from the AI service: %s" % e)


ZAI_NAME = "Z.ai"
GIGACHAT_NAME = "GigaChat"
FREE_NAME = "OVHcloud"


def providers_from_settings(s):
    out = []
    if settings.key_looks_set(s.get("gemini_key")):
        out.append({"name": "Gemini", "base_url": s["gemini_url"], "api_key": s["gemini_key"].strip(),
                    "model": s["gemini_model"], "max_tokens": 800, "timeout": 40,
                    "extra_body": {"reasoning_effort": "low"}, "busy_fallback_models": True})
    if settings.key_looks_set(s.get("groq_key")):
        out.append({"name": "Groq", "base_url": s["groq_url"], "api_key": s["groq_key"].strip(),
                    "model": s["groq_model"], "max_tokens": 800, "timeout": 30,
                    "extra_body": {"reasoning_effort": "low"}})
    if settings.key_looks_set(s.get("zai_key")):
        # GLM Flash models are free; thinking off keeps answers quick and inside max_tokens.
        out.append({"name": ZAI_NAME, "base_url": s["zai_url"], "api_key": s["zai_key"].strip(),
                    "model": s["zai_model"], "max_tokens": 800, "timeout": 60,
                    "extra_body": {"thinking": {"type": "disabled"}}})
    if settings.key_looks_set(s.get("gigachat_key")):
        # Each model has its own yearly free allowance, so the others stand by. One request at
        # a time per person; JSON mode isn't offered, so the prompt alone asks for JSON; Sber
        # advises leaving the temperature out.
        backups = [m.strip() for m in (s.get("gigachat_backup_models") or "").split(",") if m.strip()]
        out.append({"name": GIGACHAT_NAME, "base_url": s["gigachat_url"], "api_key": s["gigachat_key"].strip(),
                    "login_url": s["gigachat_login_url"], "model": s["gigachat_model"],
                    "fallback_models": backups, "max_tokens": 800, "timeout": 60,
                    "one_at_a_time": True, "plain_requests": True})
    if settings.is_yes(s.get("use_free_server", "no")) and s.get("free_model"):
        # No key: a few requests a minute per model and per player, so other models stand by.
        backups = [m.strip() for m in (s.get("free_backup_models") or "").split(",") if m.strip()]
        out.append({"name": FREE_NAME, "base_url": s["free_url"], "api_key": "",
                    "model": s["free_model"], "fallback_models": backups, "max_tokens": 800,
                    "timeout": 60, "extra_body": {"reasoning_effort": "low"}})
    if settings.is_yes(s.get("use_ollama", "yes")) and s.get("ollama_model"):
        out.append({"name": "Ollama", "base_url": s["ollama_url"], "api_key": "",
                    "model": s["ollama_model"], "max_tokens": 400, "timeout": 120,
                    "temperature": 0.8, "quiet_if_missing": True})
    return out


# --------------------------------------------------------------------------
# GigaChat's login: the player's key buys a pass that works for 30 minutes
# --------------------------------------------------------------------------

LOGIN_KEEP = 25 * 60
_logins = {}                       # key -> (pass, use_until)
_giga_lock = threading.RLock()     # GigaChat answers one request at a time per person


def _request_id():
    """A random UUID (version 4), which Sber wants with every login."""
    b = bytearray(os.urandom(16))
    b[6], b[8] = b[6] & 0x0f | 0x40, b[8] & 0x3f | 0x80
    h = "".join("%02x" % x for x in b)
    return "-".join((h[:8], h[8:12], h[12:16], h[16:20], h[20:]))


def _login(prov):
    key = prov["api_key"]
    known = _logins.get(key)
    if known and time.time() < known[1]:
        return known[0]
    try:
        answer = _post(prov["login_url"], b"scope=GIGACHAT_API_PERS",
                       {"Content-Type": "application/x-www-form-urlencoded",
                        "Authorization": "Basic " + key, "RqUID": _request_id()}, prov.get("timeout", 45))
    except ProviderError as e:
        if e.status == 400:
            e.status = 401         # Sber's answer to a key that isn't complete
        raise
    token = answer.get("access_token") if isinstance(answer, dict) else None
    if not token:
        raise ProviderError("the login gave no pass")
    _logins[key] = (token, time.time() + LOGIN_KEEP)
    return token


def call_provider(prov, messages, json_mode=True, max_tokens=None, temperature=None):
    if not prov.get("login_url"):
        return _call_provider(prov, messages, json_mode, max_tokens, temperature)
    with _giga_lock:
        for attempt in (0, 1):
            had_login = prov["api_key"] in _logins
            signed_in = dict(prov, api_key=_login(prov))
            try:
                return _call_provider(signed_in, messages, json_mode, max_tokens, temperature)
            except ProviderError as e:
                if e.status != 401:
                    raise
                _logins.pop(prov["api_key"], None)
                if attempt or not had_login:
                    raise          # a brand new pass was refused too


def _call_provider(prov, messages, json_mode=True, max_tokens=None, temperature=None):
    url = prov["base_url"].rstrip("/") + "/chat/completions"
    headers = {}
    if prov.get("api_key"):
        headers["Authorization"] = "Bearer " + prov["api_key"]
    body = {
        "model": prov["model"],
        "messages": messages,
        "temperature": prov.get("temperature", 0.9) if temperature is None else temperature,
        "max_tokens": max_tokens or prov.get("max_tokens", 800),
    }
    if prov.get("plain_requests"):
        del body["temperature"]
    elif json_mode:
        body["response_format"] = {"type": "json_object"}
    body.update(prov.get("extra_body") or {})
    timeout = prov.get("timeout", 45)
    try:
        result = _http_json(url, body, headers, timeout)
    except ProviderError as e:
        if e.status != 400 or prov.get("plain_requests"):
            raise
        # Some models reject JSON mode or extra options: retry once with the plain request.
        plain = {k: body[k] for k in ("model", "messages", "temperature", "max_tokens")}
        result = _http_json(url, plain, headers, timeout)
    try:
        choice = (result["choices"] or [{}])[0]
        reason = str(choice.get("finish_reason"))
        text = (choice.get("message") or {}).get("content") or ""
    except (KeyError, IndexError, TypeError, AttributeError):
        raise ProviderError("unexpected answer: %s" % str(result)[:300])
    if "blacklist" in reason:
        raise ProviderError("won't talk about this topic", refused=True)   # GigaChat's own filter
    if not text.strip():
        # "content_filter" is a safety filter, which often lets the same words through next time
        raise ProviderError("empty answer (%s)" % reason, empty=True, refused=reason == "content_filter")
    return text


# --------------------------------------------------------------------------
# When a service is busy (HTTP 5xx, e.g. Gemini's "503 model is overloaded")
# --------------------------------------------------------------------------

BUSY_STATUSES = (500, 502, 503, 504)
RETRY_DELAYS = [1.5, 3.0]          # wait, then try the same model again
ALT_MODEL_KEEP = 15 * 60           # keep using a model that worked while the main one was busy
MODEL_LIST_KEEP = 6 * 3600
_alt_model = {}                    # provider name -> (model, use_until)
_model_list = {}                   # provider name -> (ids, fetched_at)
_SKIP_MODEL_WORDS = ("image", "tts", "audio", "live", "embed", "native", "computer", "robotics",
                     "thinking", "learnlm", "aqa", "veo", "imagen")


def is_busy(e):
    return e.status in BUSY_STATUSES


def _list_models(prov):
    """Model ids this key can use, from the service itself (no hard-coded names to go stale)."""
    from simulka import web
    name = prov["name"]
    cached = _model_list.get(name)
    if cached and time.time() - cached[1] < MODEL_LIST_KEEP:
        return cached[0]
    url = prov["base_url"].rstrip("/") + "/models"
    try:
        status, _, body = web.request("GET", url, None, {"Authorization": "Bearer " + prov["api_key"]},
                                      timeout=20)
        ids = []
        if status == 200:
            for item in json.loads(body.decode("utf-8")).get("data", []):
                mid = str(item.get("id", ""))
                ids.append(mid[len("models/"):] if mid.startswith("models/") else mid)
    except Exception as e:
        core.log_error("%s model list failed: %r" % (name, e))
        ids = []
    _model_list[name] = (ids, time.time())
    return ids


def _version(model_id):
    m = re.search(r"(\d+(?:\.\d+)?)", model_id)
    return float(m.group(1)) if m else 0.0


def alternative_models(prov, limit=2):
    """Other text models of the same family to try while the main one is overloaded."""
    main = prov["model"]
    family = "flash" if "flash" in main else None
    out = []
    for mid in _list_models(prov):
        low = mid.lower()
        if mid == main or (family and family not in low) or any(w in low for w in _SKIP_MODEL_WORDS):
            continue
        out.append(mid)
    # stable before preview/experimental, newest first, lighter (more free quota) first
    out.sort(key=lambda m: (("preview" in m or "exp" in m), -_version(m), "lite" not in m))
    return out[:limit]


def call_with_retries(prov, messages, json_mode=True, max_tokens=None, temperature=None, usable=None):
    """call_provider, but rides out short overloads and empty answers: retries, then (Gemini)
    other models. usable(text) says whether the answer has the words we asked for."""
    name = prov["name"]

    def ask(p, tokens):
        text = call_provider(p, messages, json_mode, tokens, temperature)
        if usable is not None and not usable(text):
            raise ProviderError("no words in the answer: %s" % text.strip()[:120], empty=True)
        return text

    alt = _alt_model.get(name)
    first = prov
    if alt and alt[1] > time.time():
        first = dict(prov, model=alt[0])
    last = None
    tokens = max_tokens
    for delay in [0.0] + list(RETRY_DELAYS):
        if delay and not (last is not None and last.empty):
            time.sleep(delay)
        try:
            return ask(first, tokens)
        except ProviderError as e:
            last = e
            if e.empty:
                core.log_error("%s: %s, asking again" % (name, e))
                # thinking models can use up the whole length before the first word
                tokens = 2 * (max_tokens or prov.get("max_tokens", 800))
                continue
            if e.status == 429 and prov.get("one_at_a_time"):
                continue  # another request is still running: wait and try the same model again
            if e.status in (402, 404, 429) and prov.get("fallback_models"):
                break  # this model's limit is used up, or it's gone: go straight to the next model
            if not is_busy(e):
                raise
    if prov.get("busy_fallback_models"):
        backups = alternative_models(prov)
    elif prov.get("fallback_models"):
        backups = [prov["model"]] + list(prov["fallback_models"])
    else:
        raise last
    for model in backups:
        if model == first["model"]:
            continue
        try:
            text = ask(dict(prov, model=model), tokens)
            if not last.empty:
                _alt_model[name] = (model, time.time() + ALT_MODEL_KEEP)
            core.log_error("%s: %s %s, used %s instead" % (
                name, first["model"], "gave empty answers" if last.empty else "was busy", model))
            return text
        except ProviderError as e:
            core.log_error("%s: backup model %s failed: %s" % (name, model, e))
            if e.refused and not e.empty:
                raise
            if not is_busy(e) and e.status not in (400, 404):
                last = e
    _alt_model.pop(name, None)
    raise last


def friendly_error(name, e):
    if e.refused:
        return texts.t("err_refused", name=name)
    if e.empty:
        return texts.t("err_empty", name=name)
    if e.status in (401, 403) and name == FREE_NAME:
        return texts.t("err_blocked", name=name)
    if e.status in (400, 401, 403) and name != "Ollama":
        if e.status == 400 and "key" not in (e.body or "").lower():
            return texts.t("err_rejected", name=name)
        return texts.t("err_key", name=name)
    if e.status == 404:
        return texts.t("err_model", name=name)
    if e.status in (402, 429):
        return texts.t("err_limit", name=name)
    if is_busy(e):
        return texts.t("err_busy", name=name)
    if e.status is None and name == "Ollama":
        return texts.t("err_ollama")
    return texts.t("err_other", name=name, detail=e)


class ProviderChain(object):
    """Tries providers in order and skips the ones that are cooling down."""

    def __init__(self):
        self.cooldown_until = {}
        self.last_error = {}
        self.usage = None

    def _usage_path(self):
        return os.path.join(core.data_dir(), "usage.json")

    def _load_usage(self):
        if self.usage is None:
            self.usage = _read_json(self._usage_path(), {})
        if self.usage.get("day") != time.strftime("%Y-%m-%d"):
            self.usage = {"day": time.strftime("%Y-%m-%d"), "counts": {}}
        return self.usage

    def _count(self, name):
        with _lock:
            usage = self._load_usage()
            usage["counts"][name] = usage["counts"].get(name, 0) + 1
            _write_json(self._usage_path(), usage)

    def _cool(self, name, err):
        if err.refused or err.empty:
            return                 # the service itself works
        if err.status == 402:      # GigaChat: this year's free allowance is used up
            secs = 1800
        elif err.status == 429:
            body = (err.body or "").lower()
            daily = "per day" in body or "perday" in body or "daily" in body or "rpd" in body
            secs = err.retry_after or (1800 if daily else 60)
        elif err.status in (401, 403, 404):
            secs = 600
        elif err.status is not None and err.status >= 500:
            secs = 20
        else:
            secs = 30
        with _lock:
            self.cooldown_until[name] = time.time() + secs

    def status(self, provs):
        now = time.time()
        with _lock:
            counts = self._load_usage()["counts"]
        return [{"name": p["name"], "model": p["model"],
                 "paused_for": max(0, int(self.cooldown_until.get(p["name"], 0) - now)),
                 "last_error": self.last_error.get(p["name"], ""),
                 "used_today": counts.get(p["name"], 0)} for p in provs]

    def complete(self, provs, messages, json_mode=True, max_tokens=None, temperature=None, usable=None):
        """Returns (text, provider_name). Raises ProviderError if every provider fails."""
        if not provs:
            raise ProviderError(texts.t("err_no_key"))
        now = time.time()
        fresh = [p for p in provs if self.cooldown_until.get(p["name"], 0) <= now]
        stale = [p for p in provs if p not in fresh]
        problems = []
        for prov in fresh + stale:
            name = prov["name"]
            try:
                text = call_with_retries(prov, messages, json_mode=json_mode,
                                         max_tokens=max_tokens, temperature=temperature, usable=usable)
                self.last_error[name] = ""
                self._count(name)
                return text, name
            except ProviderError as e:
                self._cool(name, e)
                self.last_error[name] = friendly_error(name, e)
                core.log_error("%s failed: %s %s" % (name, e, (e.body or "")[:300]))
                if not (prov.get("quiet_if_missing") and e.status is None and problems):
                    problems.append(self.last_error[name])
        message = texts.t("err_none", problems="; ".join(problems))
        if not any(p["name"] in ("Groq", ZAI_NAME, GIGACHAT_NAME, FREE_NAME) for p in provs):
            message += "\n\n" + texts.t("tip_groq")
        raise ProviderError(message)


CHAIN = ProviderChain()


# --------------------------------------------------------------------------
# Memory (plain JSON files in The Sims 4/SimulkaData/memory, see core.data_dir)
# --------------------------------------------------------------------------

def _write_json(path, data):
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _safe(part):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(part))[:60] or "x"


def _save_dir(save_id):
    return os.path.join(core.data_dir(), "memory", "save_" + _safe(save_id))


def _pair_path(save_id, a, b):
    x, y = sorted([str(a), str(b)])
    return os.path.join(_save_dir(save_id), "pair_%s_%s.json" % (_safe(x), _safe(y)))


def get_pair(save_id, a, b):
    with _lock:
        return _read_json(_pair_path(save_id, a, b), {"summary": "", "log": []})


def put_pair(save_id, a, b, data):
    with _lock:
        _write_json(_pair_path(save_id, a, b), data)


def reset_pair(save_id, a, b):
    with _lock:
        p = _pair_path(save_id, a, b)
        if os.path.exists(p):
            os.remove(p)
            return True
        return False


def undo_pair(save_id, a, b):
    with _lock:
        data = get_pair(save_id, a, b)
        removed = 0
        while data["log"] and removed < 2:  # the actor's line plus the reply
            data["log"].pop()
            removed += 1
        put_pair(save_id, a, b, data)
        return removed


UNSAVED_PREFIX = "household_"   # a new game that has no save slot yet


def _merge_notes(older, newer):
    """Older notes first, then the newer ones that aren't already there."""
    out = {"world": list(older.get("world", [])), "sims": {}}
    for note in newer.get("world", []):
        if note not in out["world"]:
            out["world"].append(note)
    for sim in list(older.get("sims", {})) + list(newer.get("sims", {})):
        if sim in out["sims"]:
            continue
        items = list(older.get("sims", {}).get(sim, []))
        items += [n for n in newer.get("sims", {}).get(sim, []) if n not in items]
        out["sims"][sim] = items
    return out


def _merge_pair(one, two):
    """Two copies of the same two Sims' conversation: every line once, in the order they were said."""
    def last(data):
        return max([line.get("t") or 0 for line in data.get("log", [])] or [0])
    older, newer = sorted((one, two), key=last)
    log = list(older.get("log", []))
    log += [line for line in newer.get("log", []) if line not in log]
    log.sort(key=lambda line: line.get("t") or 0)
    return dict(older, **dict(newer, log=log, summary=newer.get("summary") or older.get("summary") or ""))


def _merge_memory(src, dst):
    """Copy one save's memory folder into another without losing anything already there."""
    if not os.path.isdir(dst):
        os.makedirs(dst)
    for name in os.listdir(src):
        s, d = os.path.join(src, name), os.path.join(dst, name)
        if name == "notes.json":
            _write_json(d, _merge_notes(_read_json(s, {}), _read_json(d, {})))
        elif name.startswith("pair_") and os.path.exists(d):
            _write_json(d, _merge_pair(_read_json(s, {}), _read_json(d, {})))
        elif name == "thoughts.json" and os.path.exists(d):
            _write_json(d, dict(_read_json(s, {}), **_read_json(d, {})))
        elif os.path.isfile(s) and not name.endswith(".tmp") and not os.path.exists(d):
            shutil.copy2(s, d)


def _retire(folder, save_id):
    """This memory now lives in a save: keep the folder under a name nothing reads. The name can be
    taken (the same household again), and Windows then refuses to rename (SIM-042)."""
    base = "%s_moved_to_%s" % (folder, _safe(save_id))
    name, n = base, 2
    while os.path.exists(name):
        name, n = "%s_%d" % (base, n), n + 1
    os.rename(folder, name)


def carry_over_memory(old_save_id, new_save_id, household_id=None):
    """Keep a game's notes and conversations when its save slot changes.

    A new game has no save slot until it is first saved, so its memory is kept under the
    household; the first save (and "Save As" into a new slot) gives the same game a new
    slot number. Returns True if something was brought over."""
    with _lock:
        moved = False
        new_dir = _save_dir(new_save_id)
        # 1. The memory of this household from before its game was first saved.
        if household_id and not str(new_save_id).startswith(UNSAVED_PREFIX):
            unsaved = _save_dir(UNSAVED_PREFIX + str(household_id))
            if os.path.isdir(unsaved) and os.listdir(unsaved):
                _merge_memory(unsaved, new_dir)
                _retire(unsaved, new_save_id)
                core.log_error("memory of the unsaved game moved to save %s" % new_save_id)
                moved = True
        # 2. The same game saved into another slot ("Save As"): copy, if the new slot has none yet.
        if old_save_id and old_save_id != new_save_id:
            old_dir = _save_dir(old_save_id)
            if os.path.isdir(old_dir) and os.listdir(old_dir) and not (os.path.isdir(new_dir) and os.listdir(new_dir)):
                _merge_memory(old_dir, new_dir)
                core.log_error("memory of save %s copied to save %s" % (old_save_id, new_save_id))
                moved = True
        return moved


def _has_memory(folder):
    return os.path.isdir(folder) and any(not n.endswith(".tmp") for n in os.listdir(folder))


def _copy_memory(src, dst):
    if not os.path.isdir(dst):
        os.makedirs(dst)
    for name in os.listdir(src):
        s = os.path.join(src, name)
        if os.path.isfile(s) and not name.endswith(".tmp"):
            shutil.copy2(s, os.path.join(dst, name))


def _set_aside(folder):
    """Keep the one most recent copy of memory that a save replaced, just in case."""
    if not _has_memory(folder):
        return
    spare = folder + "_replaced"
    if os.path.isdir(spare):
        shutil.rmtree(spare)
    os.rename(folder, spare)


def follow_save(old_save_id, new_save_ids, sim_ids=()):
    """The game was just saved into these slots, so each now holds this game: give it this
    game's notes and conversations. A slot saved over another game loses that game's memory
    with it (one spare copy is kept as save_<slot>_replaced).
    sim_ids: the Sims of this game. A slot that already has memory about them is this same game,
    so memory from before the game had a slot is added to it and never replaces it (SIM-042)."""
    with _lock:
        ids = set(str(i) for i in sim_ids)
        unsaved = str(old_save_id).startswith(UNSAVED_PREFIX)
        src = _save_dir(old_save_id)
        has = _has_memory(src)
        done = []
        for new_id in new_save_ids:
            if str(new_id) == str(old_save_id):
                continue
            dst = _save_dir(new_id)
            if (unsaved or not has) and _has_memory(dst) and _sims_in(dst) & ids:
                if has:
                    _merge_memory(src, dst)
                    done.append(str(new_id))
                continue
            _set_aside(dst)
            if has:
                _copy_memory(src, dst)
                done.append(str(new_id))
        if done:
            core.log_error("memory of save %s went with the game to save %s" % (old_save_id, ", ".join(done)))
            if unsaved:
                _retire(src, done[0])
        return bool(done)


def _sims_in(folder):
    """The Sim ids a save's memory is about: from notes.json, thoughts.json and the pair_<a>_<b>.json names."""
    ids = set(_read_json(os.path.join(folder, "notes.json"), {}).get("sims", {}))
    ids.update(_read_json(os.path.join(folder, "thoughts.json"), {}))
    for name in os.listdir(folder):
        m = re.match(r"pair_(.+)_(.+)\.json$", name)
        if m:
            ids.update(m.groups())
    return ids


def adopt_lost_memory(save_id, sim_ids):
    """A saved game whose slot has no memory at all gets it from the most recent other save of
    the same game: one whose notes or conversations are about these same Sims (Sim ids differ
    between games). Brings back memory that versions up to 0.13.0 left under an older slot
    after "Save As" when the notes weren't opened again before leaving the game."""
    with _lock:
        dst = _save_dir(save_id)
        if _has_memory(dst):
            return False
        root = os.path.join(core.data_dir(), "memory")
        ids = set(str(i) for i in sim_ids)
        if not ids or not os.path.isdir(root):
            return False
        best, best_time = None, -1.0
        for name in os.listdir(root):
            folder = os.path.join(root, name)
            if (folder == dst or not name.startswith("save_") or "_moved_to_" in name
                    or name.endswith("_replaced") or not _has_memory(folder)):
                continue
            if not (_sims_in(folder) & ids):
                continue
            newest = max(os.path.getmtime(os.path.join(folder, n)) for n in os.listdir(folder))
            if newest > best_time:
                best, best_time = folder, newest
        if best is None:
            return False
        _copy_memory(best, dst)
        core.log_error("save %s had no memory; brought it from %s" % (save_id, os.path.basename(best)))
        return True


def recover_memory(save_id, sim_ids):
    """SIM-042: up to 0.18.5, moving house made the game look new, and its next save put old or no
    memory in place of the save's own. What was pushed aside is still in the memory folder: add it
    back, once, to the save it belongs to. Only folders from before this version are used (listed
    in recover.json the first time), so notes deleted later don't come back."""
    with _lock:
        root = os.path.join(core.data_dir(), "memory")
        if not os.path.isdir(root):
            return False
        list_path = os.path.join(root, "recover.json")
        left = _read_json(list_path, None)
        if left is None:
            left = sorted(n for n in os.listdir(root) if n.startswith("save_")
                          and (n.endswith("_replaced") or n.startswith("save_" + UNSAVED_PREFIX)))
            _write_json(list_path, left)
        ids = set(str(i) for i in sim_ids)
        dst = _save_dir(save_id)
        used = []
        for name in left:
            folder = os.path.join(root, name)
            if folder == dst or not os.path.isdir(folder):
                continue
            mine = (name == os.path.basename(dst) + "_replaced" if name.endswith("_replaced")
                    else "_moved_to_" not in name or name.endswith("_moved_to_" + _safe(save_id)))
            if mine and _sims_in(folder) & ids:
                used.append(name)
        used.sort(key=lambda n: -max(os.path.getmtime(os.path.join(root, n, f)) for f in os.listdir(os.path.join(root, n))))
        for name in used:                     # newest first: each one's notes go before the later ones
            folder = os.path.join(root, name)
            _merge_memory(folder, dst)
            if name.startswith("save_" + UNSAVED_PREFIX) and "_moved_to_" not in name:
                _retire(folder, save_id)
        if used:
            _write_json(list_path, [n for n in left if n not in used])
            core.log_error("save %s: brought back memory from %s" % (save_id, ", ".join(used)))
        return bool(used)


def _notes_path(save_id):
    return os.path.join(_save_dir(save_id), "notes.json")


def get_notes(save_id):
    with _lock:
        return _read_json(_notes_path(save_id), {"world": [], "sims": {}})


def add_note(save_id, sim_id, text):
    with _lock:
        notes = get_notes(save_id)
        if sim_id in (None, "", "world"):
            notes["world"].append(text)
        else:
            notes["sims"].setdefault(str(sim_id), []).append(text)
        _write_json(_notes_path(save_id), notes)


def clear_notes(save_id, sim_id):
    with _lock:
        notes = get_notes(save_id)
        if sim_id in (None, "", "world"):
            notes["world"] = []
        else:
            notes["sims"].pop(str(sim_id), None)
        _write_json(_notes_path(save_id), notes)


# --------------------------------------------------------------------------
# Thoughts (SIM-019): the last few of each Sim's, so they don't repeat and conversations
# can follow on from them
# --------------------------------------------------------------------------

THOUGHTS_KEPT = 6


def _thoughts_path(save_id):
    return os.path.join(_save_dir(save_id), "thoughts.json")


def get_thoughts(save_id, sim_id):
    with _lock:
        return list(_read_json(_thoughts_path(save_id), {}).get(str(sim_id), []))


def add_thought(save_id, sim_id, text):
    with _lock:
        data = _read_json(_thoughts_path(save_id), {})
        items = data.get(str(sim_id), []) + [text]
        data[str(sim_id)] = items[-THOUGHTS_KEPT:]
        _write_json(_thoughts_path(save_id), data)


def recent_talks(save_id, sim_id, pairs=3, lines=4):
    """The Sim's most recent conversations: (summary, last lines) of up to `pairs` of them."""
    folder = _save_dir(save_id)
    me = _safe(sim_id)
    found = []
    with _lock:
        try:
            names = os.listdir(folder)
        except OSError:
            return []
        for name in names:
            m = re.match(r"pair_(.+)_(.+)\.json$", name)
            if m and me in m.groups():
                path = os.path.join(folder, name)
                found.append((os.path.getmtime(path), path))
        out = []
        for _, path in sorted(found, reverse=True)[:pairs]:
            pair = _read_json(path, {"summary": "", "log": []})
            out.append((pair.get("summary") or "",
                        ["%s: %s" % (e.get("who"), e.get("text")) for e in pair.get("log", [])[-lines:]]))
        return out


# --------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------

def describe_sim(s):
    if not s:
        return "unknown"
    who = " ".join(x for x in (s.get("age"), s.get("gender"), s.get("species")) if x)
    bits = [("%s (%s)" % (s.get("name", "?"), who)) if who else s.get("name", "?")]
    for key, label in (("traits", "traits"), ("aspiration", "aspiration"), ("mood", "current mood"),
                       ("career", "career"), ("buffs", "feeling"), ("occult", "occult"),
                       ("household", "household"), ("people", "family and close people")):
        value = s.get(key)
        if value:
            bits.append("%s: %s" % (label, ", ".join(value) if isinstance(value, list) else value))
    return "; ".join(bits)


def build_messages(req, pair, notes, language="English", recent_lines=14, thoughts=None):
    actor = req.get("actor") or {}
    target = req.get("target") or {}
    ctx = req.get("context") or {}
    style = req.get("style", "talk")
    an, tn = actor.get("name", "Someone"), target.get("name", "Someone")

    system = (
        "You write dialogue for characters in a life-simulation game. "
        "You are {tn}. Stay fully in character: speak the way someone with {tn}'s traits, "
        "age, mood and relationship to {an} would actually talk. Keep it casual and natural, "
        "1 to 3 short sentences, no narration, no emojis, no stage directions. "
        "Never mention being an AI, a game, players or Sims as a game concept. "
        "Remember earlier conversations and refer back to them when it fits. "
        "Write the dialogue in {lang}.\n"
        "Answer ONLY with a JSON object with these keys:\n"
        '  "actor_line": what {an} said (repeat it if given, otherwise write it in {an}\'s voice),\n'
        '  "reply": {tn}\'s spoken answer,\n'
        '  "mood": {tn}\'s mood after this, one of: {moods},\n'
        '  "action": a fitting gesture, one of: {actions} (use "none" if nothing fits).'
    ).format(tn=tn, an=an, lang=language, moods=", ".join(MOODS), actions=", ".join(ACTIONS))

    lines = ["SPEAKER: " + describe_sim(actor), "YOU (%s): " % tn + describe_sim(target)]
    rel = ctx.get("relationship") or {}
    rel_bits = []
    if rel.get("friendship") is not None:
        rel_bits.append("friendship %s/100" % rel["friendship"])
    if rel.get("romance") is not None:
        rel_bits.append("romance %s/100" % rel["romance"])
    if rel.get("bits"):
        rel_bits.append(", ".join(rel["bits"]))
    if rel_bits:
        lines.append("RELATIONSHIP between them: " + "; ".join(rel_bits))
    where = ["%s: %s" % (k, ctx[k]) for k in ("location", "world", "time", "weekday", "season") if ctx.get(k)]
    if where:
        lines.append("SETTING: " + "; ".join(where))
    if not ctx.get("nearby", True):
        lines.append("They are texting each other by phone, not talking face to face. Write the reply as a "
                     "short text message, with nothing that needs being together. Use action \"none\".")
    if notes.get("world"):
        lines.append("STORY NOTES for this save: " + " | ".join(notes["world"]))
    sim_notes = []
    for sim in (actor, target):
        for n in notes.get("sims", {}).get(str(sim.get("id")), []):
            sim_notes.append("%s: %s" % (sim.get("name"), n))
    if sim_notes:
        lines.append("NOTES about the characters: " + " | ".join(sim_notes))
    if thoughts:
        lines.append("WHAT YOU (%s) HAVE BEEN THINKING LATELY: " % tn + " | ".join(thoughts[-3:]))
    if pair.get("summary"):
        lines.append("WHAT HAPPENED BEFORE between them: " + pair["summary"])
    recent = pair.get("log", [])[-recent_lines:]
    if recent:
        lines.append("RECENT CONVERSATION:")
        for entry in recent:
            lines.append("  %s: %s" % (entry.get("who"), entry.get("text")))
    said = (req.get("message") or "").strip()
    if said:
        lines.append('\nNOW {an} says to you: "{said}"'.format(an=an, said=said))
    else:
        lines.append("\nNOW: " + STYLE_PROMPTS.get(style, STYLE_PROMPTS["talk"]).format(actor=an, target=tn))
    lines.append("Reply as %s, in JSON." % tn)
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(lines)}]


def _plain_words(cleaned, data):
    """For an answer that isn't the JSON object we asked for: its text, or "" when it's only
    broken or cut-off JSON, which must never be shown to the player."""
    if isinstance(data, list) or cleaned.startswith("{"):
        return ""
    return cleaned


def _has_words(text):
    return bool(text.strip(" .\u2026\"'\n\t"))


def parse_reply(text):
    """Pull the JSON object out of the model's answer; fall back to plain text.
    "reply" is "" when the answer has none."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    data = None
    try:
        data = json.loads(cleaned)
    except ValueError:
        m = re.search(r"\{.*\}", cleaned, re.S)
        if m:
            try:
                data = json.loads(m.group(0))
            except ValueError:
                data = None
    if not isinstance(data, dict):
        return {"actor_line": "", "reply": _plain_words(cleaned, data).strip().strip('"'), "mood": "fine", "action": "none"}
    reply = str(data.get("reply") or data.get("response") or data.get("text") or "").strip()
    mood = str(data.get("mood") or "fine").strip().lower()
    action = str(data.get("action") or "none").strip().lower().replace(" ", "_").replace("-", "_")
    return {"actor_line": str(data.get("actor_line") or "").strip(),
            "reply": reply,
            "mood": mood if mood in MOODS else "fine",
            "action": action if action in ACTIONS else "none"}


def _summarize(provs, pair, an, tn, old_entries):
    transcript = "\n".join("%s: %s" % (e.get("who"), e.get("text")) for e in old_entries)
    prompt = ("Summarize the shared history between {an} and {tn} in at most 120 words, written as "
              "plain notes (facts, promises, feelings, plans, running jokes). Keep everything important "
              "from the earlier summary.\n\nEarlier summary: {prev}\n\nConversation to fold in:\n{t}"
              ).format(an=an, tn=tn, prev=pair.get("summary") or "(none)", t=transcript)
    text, _ = CHAIN.complete(provs, [{"role": "user", "content": prompt}], json_mode=False,
                             max_tokens=600, temperature=0.3)
    return text.strip()


def build_thought_messages(req, notes, talks, thoughts, language="English"):
    """SIM-019: one short inner thought of a Sim, from their mood, feelings, traits, family,
    the player's notes and their recent conversations."""
    sim = req.get("sim") or {}
    ctx = req.get("context") or {}
    name = sim.get("name", "Someone")
    system = (
        "You write the inner thoughts of characters in a life-simulation game. "
        "Write one private thought that {name} is thinking right now, in the first person, "
        "the way someone with {name}'s traits, age, mood and life would think it: "
        "1 or 2 short sentences, casual, specific to their life, no narration, no emojis, "
        "no quotation marks. It can be about how they feel, someone they know, something that "
        "happened, a worry, a wish or a plan. "
        "Never mention being an AI, a game, players or Sims as a game concept. "
        "Write the thought in {lang}.\n"
        "Answer ONLY with a JSON object with these keys:\n"
        '  "thought": the thought,\n'
        '  "mood": {name}\'s mood, one of: {moods}.'
    ).format(name=name, lang=language, moods=", ".join(MOODS))
    lines = ["CHARACTER: " + describe_sim(sim)]
    where = ["%s: %s" % (k, ctx[k]) for k in ("location", "world", "time", "weekday", "season") if ctx.get(k)]
    if where:
        lines.append("SETTING: " + "; ".join(where))
    if notes.get("world"):
        lines.append("STORY NOTES for this save: " + " | ".join(notes["world"]))
    mine = notes.get("sims", {}).get(str(sim.get("id")), [])
    if mine:
        lines.append("NOTES about %s: " % name + " | ".join(mine))
    for summary, recent in talks:
        if summary:
            lines.append("EARLIER: " + summary)
        if recent:
            lines.append("A RECENT CONVERSATION:\n" + "\n".join("  " + x for x in recent))
    if thoughts:
        lines.append("RECENT THOUGHTS (think something new, don't repeat them): " + " | ".join(thoughts))
    lines.append("\nWhat is %s thinking right now? JSON only." % name)
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n".join(lines)}]


def parse_thought(text):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    data = None
    for candidate in (cleaned, (re.search(r"\{.*\}", cleaned, re.S) or [None])[0]):
        if candidate:
            try:
                data = json.loads(candidate)
                break
            except ValueError:
                data = None
    if not isinstance(data, dict):
        thought, mood = _plain_words(cleaned, data), "fine"
    else:
        thought = str(data.get("thought") or data.get("reply") or data.get("text") or "")
        mood = str(data.get("mood") or "fine").strip().lower()
    thought = thought.strip().strip('"\u201c\u201d\u00ab\u00bb').strip()
    return {"thought": thought, "mood": mood if mood in MOODS else "fine"}


def think(req):
    """SIM-019, from a background thread: {"ok", "thought", "mood"} or {"ok": False, "error"}."""
    s = settings.load()
    provs = providers_from_settings(s)
    save_id = req.get("save_id", "default")
    sim_id = (req.get("sim") or {}).get("id")
    messages = build_thought_messages(req, get_notes(save_id), recent_talks(save_id, sim_id),
                                      get_thoughts(save_id, sim_id), language=s.get("language") or "English")
    try:
        text, used = CHAIN.complete(provs, messages, usable=lambda x: _has_words(parse_thought(x)["thought"]))
    except ProviderError as e:
        return {"ok": False, "error": str(e)}
    out = parse_thought(text)
    add_thought(save_id, sim_id, out["thought"])
    out.update({"ok": True, "provider": used})
    return out


# --------------------------------------------------------------------------
# The one call the game makes (from a background thread)
# --------------------------------------------------------------------------

def chat(req):
    s = settings.load()
    provs = providers_from_settings(s)
    save_id = req.get("save_id", "default")
    actor, target = req.get("actor") or {}, req.get("target") or {}
    a, b = actor.get("id"), target.get("id")
    an, tn = actor.get("name", "?"), target.get("name", "?")
    pair = get_pair(save_id, a, b)
    messages = build_messages(req, pair, get_notes(save_id), language=s.get("language") or "English",
                              thoughts=get_thoughts(save_id, b))
    try:
        text, used = CHAIN.complete(provs, messages, usable=lambda x: _has_words(parse_reply(x)["reply"]))
    except ProviderError as e:
        return {"ok": False, "error": str(e)}
    out = parse_reply(text)
    actor_line = (req.get("message") or "").strip() or out["actor_line"]
    stamp = int(time.time())
    if actor_line:
        pair["log"].append({"who": an, "text": actor_line, "t": stamp})
    pair["log"].append({"who": tn, "text": out["reply"], "t": stamp, "mood": out["mood"]})
    try:
        limit = max(12, int(s.get("memory_lines") or 30))
    except ValueError:
        limit = 30
    if len(pair["log"]) > limit:
        try:
            pair["summary"] = _summarize(provs, pair, an, tn, pair["log"][:-10])
            pair["log"] = pair["log"][-10:]
        except Exception as e:
            core.log_error("summary failed: %r" % (e,))
            pair["log"] = pair["log"][-limit:]
    put_pair(save_id, a, b, pair)
    out.update({"ok": True, "provider": used, "actor_line": actor_line})
    return out


def test_connection():
    """chat.test: one tiny request to every configured AI, so players can check their keys."""
    s = settings.load()
    provs = providers_from_settings(s)
    if not provs:
        return {"ok": False, "error": texts.t("err_no_key")}
    lines = []
    msgs = [{"role": "user", "content": 'Answer with JSON: {"reply": "Sul sul!"}'}]
    for p in provs:
        start = time.time()
        try:
            call_with_retries(p, msgs, max_tokens=200)
            lines.append(texts.t("works", name=p["name"], secs="%.1f" % (time.time() - start)))
        except ProviderError as e:
            lines.append(friendly_error(p["name"], e))
    return {"ok": True, "info": "\n".join(lines)}
