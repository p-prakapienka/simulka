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
    def __init__(self, message, status=None, retry_after=None, body="", refused=False, empty=False,
                 offline=False):
        Exception.__init__(self, message)
        self.offline = offline     # the service couldn't be reached at all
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
        raise ProviderError("connection failed: %s" % e, offline=not e.reached)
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


class Answer(str):
    """The words of an answer. ended: why it ended, for errors.log; cut: it stopped at the length limit."""
    ended = ""
    cut = False


def _how_it_ended(reason, usage):
    """One short line for errors.log: the finish reason and, if the service tells them, the tokens used.
    Whatever shape these fields have, this must not cost the player the answer."""
    line = " ".join(str(reason or "no reason given").split())[:40]
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("completion_tokens_details")
    counts = [(usage.get("prompt_tokens"), "in"), (usage.get("completion_tokens"), "out"),
              (details.get("reasoning_tokens") if isinstance(details, dict) else None, "thinking"),
              (usage.get("total_tokens"), "total")]
    counts = ["%d %s" % (n, what) for n, what in counts if type(n) is int]
    return line + ("; tokens: " + ", ".join(counts) if counts else "")


ZAI_NAME = "Z.ai"
GIGACHAT_NAME = "GigaChat"
FREE_NAME = "OVHcloud"


# SIM-059: Gemini's hidden thinking seems to count against max_tokens, so answers stopped after a few
# words. This comes on top of what the answer itself may use. Only for Gemini: other services may
# count max_tokens against the limit per minute. Twice the sum still fits what the models allow (8192).
GEMINI_THINKING_ROOM = 3200


def providers_from_settings(s):
    out = []
    if settings.key_looks_set(s.get("gemini_key")):
        out.append({"name": "Gemini", "base_url": s["gemini_url"], "api_key": s["gemini_key"].strip(),
                    "model": s["gemini_model"], "max_tokens": 800, "timeout": 40,
                    "thinking_room": GEMINI_THINKING_ROOM,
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
        ended = _how_it_ended(choice.get("finish_reason"), result.get("usage"))
        text = (choice.get("message") or {}).get("content") or ""
    except (KeyError, IndexError, TypeError, AttributeError):
        raise ProviderError("unexpected answer: %s" % str(result)[:300])
    if "blacklist" in reason:
        raise ProviderError("won't talk about this topic", refused=True)   # GigaChat's own filter
    if not text.strip():
        # "content_filter" is a safety filter, which often lets the same words through next time
        raise ProviderError("empty answer (%s)" % ended, empty=True, refused=reason == "content_filter")
    answer = Answer(text)
    answer.ended, answer.cut = ended, reason.lower() in ("length", "max_tokens")
    return answer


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


def _another_model_may_work(e):
    """False for what hits every model the same way: no connection, a bad key, a refused topic."""
    if e.empty:
        return True
    bad_key = e.status in (401, 403) or (e.status == 400 and "key" in (e.body or "").lower())
    return not (e.refused or e.offline or bad_key)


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
            raise ProviderError("%s (%s): %s" % (
                "answer cut off" if getattr(text, "cut", False) else "no words in the answer",
                getattr(text, "ended", "") or "no reason given", " ".join(text.split())[:120]), empty=True)
        return text

    main = prov["model"]
    alt = _alt_model.get(name)
    kept = alt[0] if alt and alt[1] > time.time() and alt[0] != main else None
    kept_error = None                  # why the kept backup was given up in this call
    model = kept or main
    last = None
    limit = (max_tokens or prov.get("max_tokens", 800)) + prov.get("thinking_room", 0)
    tokens = limit
    for delay in [0.0] + list(RETRY_DELAYS):
        if delay and not last.empty and last is not kept_error:
            time.sleep(delay)
        try:
            return ask(dict(prov, model=model), tokens)
        except ProviderError as e:
            again = last is not None and last.empty
            last = e
            if e.empty:
                core.log_error("%s: %s, asking again" % (name, e))
                # thinking models can use up the whole length before the first word
                tokens = 2 * limit
                if model == main or not again:
                    continue
            if e.status == 429 and prov.get("one_at_a_time"):
                continue  # another request is still running: wait and try the same model again
            if model != main:
                if not _another_model_may_work(e):
                    raise
                # SIM-052: back to the main model, which gets the tries that are left
                core.log_error("%s: backup model %s failed: %s; asking %s" % (name, model, e, main))
                if _alt_model.get(name) is alt:
                    _alt_model.pop(name, None)
                model, kept_error = main, e
                continue
            if e.status in (402, 404, 429) and prov.get("fallback_models"):
                break  # this model's limit is used up, or it's gone: go straight to the next model
            if kept and e.status in (400, 404, 429) and _another_model_may_work(e):
                break  # the other backups haven't been asked yet
            if not is_busy(e):
                raise
    if prov.get("busy_fallback_models"):
        backups = alternative_models(prov, limit=3)
    elif prov.get("fallback_models"):
        backups = [main] + list(prov["fallback_models"])
    else:
        raise last
    asked = model
    if kept_error is not None:         # only a busy one may work by now: after the others
        backups = [m for m in backups if m != kept] + [m for m in backups if m == kept and is_busy(kept_error)]
    backups = [m for m in backups if m != asked]
    if prov.get("busy_fallback_models"):
        # after a kept backup that took too long, one less, or the player waits even longer
        slow = kept_error is not None and kept_error.status is None and not kept_error.empty
        backups = backups[:1 if slow else 2]
    for model in backups:
        try:
            text = ask(dict(prov, model=model), tokens)
            if not last.empty:
                _alt_model[name] = (model, time.time() + ALT_MODEL_KEEP)
            core.log_error("%s: %s %s, used %s instead" % (
                name, asked, "gave empty answers" if last.empty else "was busy", model))
            return text
        except ProviderError as e:
            core.log_error("%s: backup model %s failed: %s" % (name, model, e))
            if e.refused and not e.empty:
                raise
            if e.status in (402, 429) and prov.get("busy_fallback_models"):
                continue               # only this backup's limit: what the main one said counts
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
        self.usage_problem = False     # it's in the log already

    def _usage_path(self):
        return os.path.join(core.data_dir(), "usage.json")

    def _load_usage(self):
        if self.usage is None:
            self.usage = {}
            try:
                saved = _read_json(self._usage_path(), {})
                if saved:
                    self.usage = {"day": saved["day"], "counts": {
                        k: n for k, n in saved["counts"].items() if isinstance(n, int)}}
            except Exception as e:
                self._note_usage_problem(e)
        if self.usage.get("day") != time.strftime("%Y-%m-%d"):
            self.usage = {"day": time.strftime("%Y-%m-%d"), "counts": {}}
        return self.usage

    def _note_usage_problem(self, e):
        if not self.usage_problem:
            self.usage_problem = True
            core.log_error("usage.json can't be used; counting goes on without it: %s: %s" % (type(e).__name__, e))

    def _count(self, name):
        """Whatever is wrong with the file, the AI's answer must still be shown (SIM-053)."""
        with _lock:
            usage = self._load_usage()
            usage["counts"][name] = usage["counts"].get(name, 0) + 1
            try:
                _write_json(self._usage_path(), usage)
            except Exception as e:
                self._note_usage_problem(e)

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
    core.write_text(path, json.dumps(data, ensure_ascii=False, indent=1))


def _read_json(path, default):
    """The default if there's no such file. Raises OSError if it's there but can't be read: then
    nobody knows what is in it, so it must not be written over or taken for empty.
    A damaged file is copied to SimulkaData/damaged first and then counts as the default."""
    try:
        raw = core.read_bytes(path)
    except FileNotFoundError:
        return default
    try:
        return json.loads(raw.decode("utf-8").lstrip("\ufeff"))
    except ValueError as e:
        _keep_damaged(path, raw, e)
        return default


def _keep_damaged(path, raw, problem):
    folder = os.path.join(core.data_dir(), "damaged")
    if not os.path.isdir(folder):
        os.makedirs(folder)
    base = os.path.join(folder, "%s_%s" % (os.path.basename(os.path.dirname(path)), os.path.basename(path)))
    n = 1
    while os.path.exists("%s.%d" % (base, n)):
        if core.read_bytes("%s.%d" % (base, n)) == raw:
            return                 # this one is kept already
        n += 1
    with open("%s.%d" % (base, n), "wb") as fh:
        fh.write(raw)
    core.log_error("%s is damaged (%s); kept a copy: %s.%d" % (path, problem, base, n))


def _or(default, read, *args):
    """For what the AI is told: a memory file that can't be read must not stop the Sims from talking."""
    try:
        return read(*args)
    except OSError as e:
        core.log_error("memory can't be read right now: %r" % (e,))
        return default


def _safe(part):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(part))[:60] or "x"


# A save's memory folder, exactly as named here. Anything else in the memory folder (a player's own
# save_5.old or save_5.zip, a folder _start_over is still making) is neither read nor touched.
FOLDER_NAME = re.compile(r"(save_[A-Za-z0-9_-]+)(?:\.([2-9]|[1-9][0-9]+))?")


def _versions(name):
    """The folders of one save, oldest first: save_5, save_5.2, save_5.3... There is more than one only
    while a held file keeps an older one from being put away (see _start_over)."""
    root = os.path.join(core.data_dir(), "memory")
    found = []
    for n in os.listdir(root) if os.path.isdir(root) else []:
        m = FOLDER_NAME.fullmatch(n)
        if m and m.group(1) == name and os.path.isdir(os.path.join(root, n)):
            found.append((int(m.group(2) or 1), os.path.join(root, n)))
    return [folder for _, folder in sorted(found)]


def _save_dir(save_id):
    name = "save_" + _safe(save_id)
    return (_versions(name) or [os.path.join(core.data_dir(), "memory", name)])[-1]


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
    """Forget the conversation. False if there was none. Raises OSError if that's not possible now.
    The file stays, empty, with the time of the Forget: without it the memory would look lost, and
    older copies of the conversation would come back (SIM-048, see _merge_pair)."""
    with _lock:
        folder = _save_dir(save_id)
        if _is_waiting(folder) or _is_owed(folder):
            _catch_up()
            folder = _save_dir(save_id)
        path = _pair_path(save_id, a, b)
        waiting = _is_waiting(folder)              # the conversation may still have to come
        data = _read_json(path, None)
        if data is None and not waiting and not os.path.exists(path):
            return False
        if not isinstance(data, dict):
            data = {"summary": "?", "log": []}     # damaged, or not here yet: nobody knows what was said
        now = max([time.time(), data.get("forgotten") or 0] + [line.get("t") or 0 for line in data.get("log", [])])
        owed = _is_owed(folder)
        if owed:                                   # another save still has to copy it as it is now
            _start_over(save_id, {os.path.basename(folder): None})
        put_pair(save_id, a, b, {"summary": "", "log": [], "forgotten": now})
        if owed:
            _catch_up()
        return bool(waiting or data.get("summary") or data.get("log"))


def _last_exchange(log):
    """How many lines the last exchange has (SIM-056): the answer, and what was said to get it, unless
    the AI didn't tell. Every version writes the two with the same time ("t"), and a mood only with the
    answer. The time alone isn't enough: two exchanges can have the same. Lines without any moods
    (not written by this mod's versions) count as one exchange if two different Sims said them."""
    if len(log) < 2:
        return len(log)
    said, answer = log[-2:]
    together = "mood" not in said and said.get("t") == answer.get("t") and (
        "mood" in answer or said.get("who") != answer.get("who"))
    return 2 if together else 1


def undo_pair(save_id, a, b):
    """Remove the last exchange. Returns how many lines that were; 0 if there was nothing."""
    with _lock:
        data = get_pair(save_id, a, b)
        removed = _last_exchange(data["log"])
        data["log"] = data["log"][:len(data["log"]) - removed]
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


def _after_forget(data, forgotten):
    """What this copy of a conversation has from after the Forget, which another copy knows about."""
    if (data.get("forgotten") or 0) >= forgotten:
        return data
    kept = dict(data, log=[line for line in data.get("log", []) if (line.get("t") or 0) > forgotten])
    if (data.get("since") or 0) <= forgotten:      # "since": the oldest line in the summary, if known
        kept["summary"] = ""
    return kept


def _merge_pair(one, two):
    """Two copies of the same two Sims' conversation: every line once, in the order they were said.
    Nothing from before the last Forget in either of them."""
    forgotten = max(one.get("forgotten") or 0, two.get("forgotten") or 0)
    one, two = _after_forget(one, forgotten), _after_forget(two, forgotten)

    def last(data):
        return max([line.get("t") or 0 for line in data.get("log", [])] or [0])
    older, newer = sorted((one, two), key=last)
    log = list(older.get("log", []))
    log += [line for line in newer.get("log", []) if line not in log]
    log.sort(key=lambda line: line.get("t") or 0)
    told = newer if newer.get("summary") else older
    out = dict(older, **dict(newer, log=log, summary=told.get("summary") or ""))
    out.pop("since", None)
    if told.get("since"):
        out["since"] = told["since"]
    if forgotten:
        out["forgotten"] = forgotten
    return out


def _merge_memory(src, dst):
    """Copy one save's memory folder into another without losing anything already there."""
    if not os.path.isdir(dst):
        os.makedirs(dst)
    merged, new = [], []           # read everything first: nothing changes if one file can't be read
    for name in _memory_files(src):
        s, d = os.path.join(src, name), os.path.join(dst, name)
        if name == "notes.json":
            merged.append((d, _merge_notes(_read_json(s, {}), _read_json(d, {}))))
        elif name.startswith("pair_") and os.path.exists(d):
            merged.append((d, _merge_pair(_read_json(s, {}), _read_json(d, {}))))
        elif name == "thoughts.json" and os.path.exists(d):
            merged.append((d, dict(_read_json(s, {}), **_read_json(d, {}))))
        elif os.path.isfile(s) and not os.path.exists(d):
            new.append((s, d))
    for d, data in merged:
        _write_json(d, data)
    for s, d in new:
        _copy_file(s, d)


def _copy_file(src, dst):
    def copy():
        shutil.copy2(src, dst + ".tmp")
        os.replace(dst + ".tmp", dst)
    core.patiently(copy)


def _leftovers():
    """The folders that recover_memory may still use, from recover.json. It's written the first time."""
    root = os.path.join(core.data_dir(), "memory")
    list_path = os.path.join(root, "recover.json")
    left = _read_json(list_path, None)
    if left is None:
        left = sorted(n for n in os.listdir(root) if n.startswith("save_")
                      and (n.endswith("_replaced") or n.startswith("save_" + UNSAVED_PREFIX)))
        _write_json(list_path, left)
    return left


def _not_a_leftover(folder):
    """Call before this version puts memory aside: the list of old folders must exist by then, and
    must not have this name on it, or notes deleted later would come back."""
    try:
        left, name = _leftovers(), os.path.basename(folder)
        if name in left:
            _write_json(os.path.join(os.path.dirname(folder), "recover.json"), [n for n in left if n != name])
    except OSError as e:
        core.log_error("recover.json can't be updated right now: %r" % (e,))


def _retire(folder, save_id):
    """This memory now lives in a save: keep the folder under a name nothing reads. The name can be
    taken (the same household again), and Windows then refuses to rename (SIM-042)."""
    if _is_owed(folder):
        return                     # another save still has to copy it
    base = "%s_moved_to_%s" % (folder, _safe(save_id))
    name, n = base, 2
    while os.path.exists(name):
        name, n = "%s_%d" % (base, n), n + 1
    _not_a_leftover(folder)
    core.patiently(lambda: os.rename(folder, name))


# Memory that can't be copied to a save yet, because another program holds a file, is copied later.
# Until then this file in the save's folder names the folders it still has to come from:
# {folder: None, or the Sims it must be about}. It's on disk because the player may leave the game
# first. A folder named here isn't written to, renamed or deleted, so what comes late is exactly
# what the game had when it was saved.
OWES = "late_copy.txt"


def _is_waiting(folder):
    return os.path.exists(os.path.join(folder, OWES))


def is_incomplete(save_id):
    """True while this save still has to get memory from another folder."""
    with _lock:
        return _is_waiting(_save_dir(save_id))


def _owes(folder):
    path = os.path.join(folder, OWES)
    owes = _read_json(path, {}) if _is_waiting(folder) else {}
    if isinstance(owes, dict) and all(
            FOLDER_NAME.fullmatch(name) and (sims is None or isinstance(sims, list) and all(isinstance(i, str) for i in sims))
            for name, sims in owes.items()):
        return owes
    _keep_damaged(path, core.read_bytes(path), "not a list of folders")
    return {}


def _folders():
    root = os.path.join(core.data_dir(), "memory")
    return [os.path.join(root, n) for n in sorted(os.listdir(root) if os.path.isdir(root) else [])
            if FOLDER_NAME.fullmatch(n) and "_moved_to_" not in n and not n.endswith("_replaced")
            and os.path.isdir(os.path.join(root, n))]


def _is_owed(folder):
    try:
        return any(os.path.basename(folder) in _owes(f) for f in _folders())
    except OSError:
        return True                # nobody knows right now: leave the folder alone


def _start_over(save_id, sources):
    """From now on this save's memory is only what comes from these folders (see OWES). What it had
    stays in the older folder, which nothing reads, until _catch_up can put it away. If no newer
    folder can be made, it's put away at once and the save starts over under its plain name."""
    folder = _save_dir(save_id)
    if not sources and not os.path.isdir(folder):
        return
    name, _, number = os.path.basename(folder).partition(".")
    base = os.path.join(os.path.dirname(folder), name)
    try:
        if _has_memory(folder) or _is_owed(folder):
            number = int(number or 1) + 1
            while os.path.exists("%s.%d" % (base, number)):
                number += 1
            folder = "%s.%d" % (base, number)
            try:                       # it gets its name, and so counts, only when it's complete
                _write_json(os.path.join(folder + ".tmp", OWES), sources)
                core.patiently(lambda: os.rename(folder + ".tmp", folder))
            except OSError:
                shutil.rmtree(folder + ".tmp", ignore_errors=True)
                raise
        else:
            _write_json(os.path.join(folder, OWES), sources)
    except OSError:
        # For example, another program looks into the new folder, so it can't get its name. What the
        # slot had must still not pass for this game's. If even this list can't be written, the slot is
        # empty and gets the game's memory from its other saves (see adopt_lost_memory).
        if not _put_away(_versions(name), base):
            raise
        _write_json(os.path.join(base, OWES), sources)


def _settle(folder, waiting=()):
    """Bring the memory this folder still has to get. Raises OSError if that's not possible yet.
    waiting: the folders that wait for this one. It can't wait for them (or for itself) too."""
    waiting += (os.path.basename(folder),)
    sources = {name: sims for name, sims in _owes(folder).items() if name not in waiting}
    for name, sims in sources.items():
        src = os.path.join(os.path.dirname(folder), name)
        if not os.path.isdir(src):
            continue
        _settle(src, waiting)
        if _has_memory(src) and (sims is None or _sims_in(src) & set(sims)):
            (_merge_memory if _has_memory(folder) else _copy_memory)(src, folder)
    if _is_waiting(folder):
        core.patiently(lambda: os.remove(os.path.join(folder, OWES)))
    for name in sources:
        src = os.path.join(os.path.dirname(folder), name)
        if name.startswith("save_" + UNSAVED_PREFIX) and os.path.isdir(src):
            _retire(src, os.path.basename(folder)[len("save_"):].partition(".")[0])


def _catch_up():
    """Finish what held files prevented, for all saves. Returns the last problem, or None.
    Whatever is wrong with one folder, the others still get their turn."""
    problem = None
    for folder in _folders():
        try:
            _settle(folder)
        except Exception as e:
            problem = e
    for name in sorted(set(os.path.basename(f).partition(".")[0] for f in _folders())):
        try:
            _put_away_older(name)
        except Exception as e:
            problem = e
    return problem


def _put_away_older(name):
    folders = _versions(name)
    base = os.path.join(os.path.dirname(folders[-1]), name)
    if _put_away(folders[:-1], base) and folders[-1] != base and not _is_owed(folders[-1]):
        core.patiently(lambda: os.rename(folders[-1], base))


def _put_away(folders, base):
    """Oldest first, so an older one never becomes the save's memory again. True if all are gone."""
    for folder in folders:
        if _is_owed(folder):
            return False
        _set_aside(folder, base + "_replaced")
    return True


def carry_over_memory(old_save_id, new_save_id, household_id=None):
    """Keep a game's notes and conversations when its save slot changes.

    A new game has no save slot until it is first saved, so its memory is kept under the
    household; the first save (and "Save As" into a new slot) gives the same game a new
    slot number. Returns True if something was brought over."""
    with _lock:
        moved = False
        if old_save_id != new_save_id and _is_owed(_save_dir(new_save_id)):
            _catch_up()
            if _is_owed(_save_dir(new_save_id)):       # another save still has to copy it as it is now
                _start_over(new_save_id, {os.path.basename(_save_dir(new_save_id)): None})
        new_dir = _save_dir(new_save_id)
        # 1. The memory of this household from before its game was first saved.
        if household_id and not str(new_save_id).startswith(UNSAVED_PREFIX):
            unsaved = _save_dir(UNSAVED_PREFIX + str(household_id))
            if os.path.isdir(unsaved) and os.listdir(unsaved) and not _is_owed(unsaved):
                _merge_memory(unsaved, new_dir)
                _retire(unsaved, new_save_id)
                core.log_error("memory of the unsaved game moved to save %s" % new_save_id)
                moved = True
        # 2. The same game saved into another slot ("Save As"): copy, if the new slot has none yet.
        if old_save_id and old_save_id != new_save_id:
            old_dir = _save_dir(old_save_id)
            if (_has_memory(old_dir) or _is_waiting(old_dir)) and not (_has_memory(new_dir) or _is_waiting(new_dir)):
                _start_over(new_save_id, {os.path.basename(old_dir): None})
                core.log_error("memory of save %s goes to save %s" % (old_save_id, new_save_id))
                moved = True
        problem = _catch_up()
        if problem and _is_waiting(_save_dir(new_save_id)):
            raise problem                              # it's tried again next time
        return moved


def _memory_files(folder):
    return [n for n in os.listdir(folder) if not n.endswith(".tmp") and n != OWES]


def _has_memory(folder):
    return os.path.isdir(folder) and bool(_memory_files(folder))


def _copy_memory(src, dst):
    """All or nothing, into a folder without memory: half a copy would pass for the save's own memory."""
    if not os.path.isdir(dst):
        os.makedirs(dst)
    done = []
    try:
        for name in _memory_files(src):
            s, d = os.path.join(src, name), os.path.join(dst, name)
            if os.path.isfile(s):
                _copy_file(s, d)
                done.append(d)
    except OSError:
        for d in done:
            try:
                os.remove(d)
            except OSError:
                pass
        raise


def _set_aside(folder, spare):
    """Keep the one most recent copy of memory that a save replaced, just in case."""
    if not _has_memory(folder):
        shutil.rmtree(folder)
        return
    _not_a_leftover(spare)
    if os.path.isdir(spare):
        shutil.rmtree(spare)
    core.patiently(lambda: os.rename(folder, spare))


def follow_save(old_save_id, new_save_ids, sim_ids=()):
    """The game was just saved into these slots, so each now holds this game: give it this
    game's notes and conversations. A slot saved over another game loses that game's memory
    with it (one spare copy is kept as save_<slot>_replaced).
    sim_ids: the Sims of this game. A slot that already has memory about them is this same game,
    so memory from before the game had a slot is added to it and never replaces it (SIM-042)."""
    with _lock:
        ids = set(str(i) for i in sim_ids)
        unsaved = str(old_save_id).startswith(UNSAVED_PREFIX)
        _catch_up()
        src = _save_dir(old_save_id)
        has = _has_memory(src) or _is_waiting(src)
        brought = []
        for new_id in new_save_ids:
            if str(new_id) == str(old_save_id):
                continue
            sources = {os.path.basename(src): None} if has else {}
            try:
                dst = _save_dir(new_id)
                same = False
                if (unsaved or not has) and _has_memory(dst):
                    try:
                        same = bool(_sims_in(dst) & ids)
                    except OSError:                    # whose memory is it? _settle finds out later
                        sources[os.path.basename(dst)] = sorted(ids)
                if same and not has:
                    continue
                if same and _is_owed(dst):
                    sources[os.path.basename(dst)] = None
                    same = False
                if same:
                    _write_json(os.path.join(dst, OWES), dict(_owes(dst), **sources))
                else:
                    _start_over(new_id, sources)
                if has:
                    brought.append(str(new_id))
            except OSError as e:
                core.log_error("memory of save %s could not go to save %s: %r" % (old_save_id, new_id, e))
        problem = _catch_up()
        if problem:
            core.log_error("memory files are held; the rest is done later: %r" % (problem,))
        done = [i for i in brought if not _is_waiting(_save_dir(i))]
        if done:
            core.log_error("memory of save %s went with the game to save %s" % (old_save_id, ", ".join(done)))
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
                    or name.endswith("_replaced") or not _has_memory(folder) or _is_waiting(folder)
                    or folder != _save_dir(name[len("save_"):].partition(".")[0])):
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
        left = _leftovers()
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
        for _, path in sorted(found, reverse=True):
            if len(out) == pairs:
                break
            pair = _or(None, _read_json, path, {"summary": "", "log": []})
            if pair is None or not (pair.get("summary") or pair.get("log")):
                continue                           # can't be read, or forgotten
            out.append((pair.get("summary") or "",
                        ["%s: %s" % (e.get("who"), e.get("text")) for e in pair.get("log", [])[-lines:]]))
        return out


# --------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------

# SIM-055. The first goes into every prompt, the second when these two may not be romantic
# (game.can_flirt, worked out on the game thread and sent along as "romance"). Two unrelated teens may
# flirt, as in the game, so the first says "younger than teens"; sexual content about them is never allowed.
NO_ROMANCE_EVER = ("Never write romance involving children younger than teens, between relatives, or between a teen "
                   "and an adult. Never write anything sexual about a child or a teen. Both rules always hold, "
                   "also when talking or thinking about other people. ")
NO_ROMANCE_HERE = ("Nothing romantic, flirty or sexual is allowed between {an} and {tn}: write nothing like that "
                   "for either of them, whatever {an}'s message, the notes, their moods, the memory of earlier "
                   "conversations or their relationship say. Affection between family or friends is fine. "
                   "If {an} says something romantic, {tn} turns it down or takes it innocently, in character, "
                   "without a lecture. ")


def _moods(romance):
    return [m for m in MOODS if romance or m != "flirty"]


def _actions(romance):
    return [a for a in ACTIONS if romance or a != "kiss"]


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
    romance = bool(req.get("romance"))
    rules = NO_ROMANCE_EVER + ("" if romance else NO_ROMANCE_HERE.format(an=an, tn=tn))

    system = (
        "You write dialogue for characters in a life-simulation game. "
        "You are {tn}. Stay fully in character: speak the way someone with {tn}'s traits, "
        "age, mood and relationship to {an} would actually talk. Keep it casual and natural, "
        "1 to 3 short sentences, no narration, no emojis, no stage directions. "
        "Never mention being an AI, a game, players or Sims as a game concept. "
        "Remember earlier conversations and refer back to them when it fits. "
        "{rules}"
        "Write the dialogue in {lang}.\n"
        "Answer ONLY with a JSON object with these keys:\n"
        '  "actor_line": what {an} said (repeat it if given, otherwise write it in {an}\'s voice),\n'
        '  "reply": {tn}\'s spoken answer,\n'
        '  "mood": {tn}\'s mood after this, one of: {moods},\n'
        '  "action": a fitting gesture, one of: {actions} (use "none" if nothing fits).'
    ).format(tn=tn, an=an, lang=language, rules=rules, moods=", ".join(_moods(romance)),
             actions=", ".join(_actions(romance)))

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


# Pieces of code in a text (SIM-054): code fences, our keys, and the start of a JSON object or list,
# cut off or not. "[laughs]", "{sighs}" and smileys such as ":{" are normal text.
_CODE = re.compile(r"""
    ```
  | actor_line
  | Q (?:reply|response|text|mood|action|thought) \s* Q \s* :
  | \{ \s* (?: [{}\[] | D \w | S \w+ S \s* (?: : | $ ) | S \w* $ )
  | (?<! [:;=8'-] ) \{ \s* (?: D | \w+ \s* : | \w* $ )
  | \[ \s* (?: \{ | \] )
  | \[ \s* D [^"\u201c\u201d\u201e]* D \s* [,\]]
  | \[ \s* S [^\[\]]*? S \s* [,\]]
  | \[ \s* (?: D | S ) [^\]]* $
  | \[ \s* (?: (?: -?[\d.]+ | true | false | null ) \s* , \s* )+ (?: -?[\d.]+ | true | false | null )? \s* (?: \] | $ )
""".replace("Q", r"""\\?["'`\u201c\u201d\u201e\u2018\u2019\u201a\u00ab\u00bb]""")
   .replace("D", r"""\\?["\u201c\u201d\u201e]""")
   .replace("S", r"""\\?['\u2018\u2019\u201a]"""), re.X | re.I)


def _plain_words(text, cleaned, data):
    """For an answer that isn't the JSON object we asked for: its text, or "" when there's
    broken or cut-off JSON in it, which must never be shown to the player."""
    whole = cleaned if text.startswith("```") and text.endswith("```") else text
    if isinstance(data, list) or cleaned.startswith("{") or _CODE.search(whole):
        return ""
    return cleaned


def _value_words(value):
    """The same for one value of a good JSON object."""
    if isinstance(value, (dict, list)) or _CODE.search(str(value or "")):
        return ""
    return str(value or "").strip()


def _has_words(text):
    return bool(text.strip(" .\u2026\"'\n\t"))


def parse_reply(text, romance=False, said=""):
    """Pull the JSON object out of the model's answer; fall back to plain text.
    "reply" is "" when the answer has none, or code in it. romance: may these two flirt and kiss?
    said: what the player typed; the AI repeats it, so code in it isn't the AI's mistake."""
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
        return {"actor_line": "", "reply": _plain_words(text.strip(), cleaned, data).strip().strip('"'), "mood": "fine", "action": "none"}
    reply = _value_words(data.get("reply") or data.get("response") or data.get("text"))
    actor_line = _value_words(data.get("actor_line"))
    if data.get("actor_line") and not actor_line and str(data["actor_line"]).strip() and not _CODE.search(said):
        reply = ""
    mood = str(data.get("mood") or "fine").strip().lower()
    action = str(data.get("action") or "none").strip().lower().replace(" ", "_").replace("-", "_")
    return {"actor_line": actor_line,
            "reply": reply,
            "mood": mood if mood in _moods(romance) else "fine",
            "action": action if action in _actions(romance) else "none"}


def _summarize(provs, pair, an, tn, old_entries):
    transcript = "\n".join("%s: %s" % (e.get("who"), e.get("text")) for e in old_entries)
    prompt = ("Summarize the shared history between {an} and {tn} in at most 120 words, written as "
              "plain notes (facts, promises, feelings, plans, running jokes). Keep everything important "
              "from the earlier summary.\n\nEarlier summary: {prev}\n\nConversation to fold in:\n{t}"
              ).format(an=an, tn=tn, prev=pair.get("summary") or "(none)", t=transcript)
    text, _ = CHAIN.complete(provs, [{"role": "user", "content": prompt}], json_mode=False,
                             max_tokens=600, temperature=0.3,
                             usable=lambda x: not getattr(x, "cut", False))   # half of it would replace the old lines
    return text.strip()


def _add_lines(save_id, a, b, lines):
    """Add to what is remembered now: it may have changed while the AI was answering (SIM-047)."""
    with _lock:
        pair = get_pair(save_id, a, b)
        stamp = max(time.time(), (pair.get("forgotten") or 0) + 0.001)
        pair["log"] += [dict(line, t=stamp) for line in lines]
        put_pair(save_id, a, b, pair)


_shortening = set()                # conversations that the AI is summarizing now


def _shorten(provs, save_id, a, b, an, tn, limit):
    """When the conversation is longer than the limit, put all but its last 10 lines into the summary.
    The AI needs seconds for that, so the lock is free meanwhile, and the summary only counts
    if the lines in it are all still there afterwards."""
    key = (str(save_id),) + tuple(sorted((str(a), str(b))))
    with _lock:
        pair = get_pair(save_id, a, b)
        if len(pair["log"]) <= limit or key in _shortening:
            return
        _shortening.add(key)
    try:
        old = pair["log"][:-10]
        try:
            summary = _summarize(provs, pair, an, tn, old)
        except Exception as e:
            core.log_error("summary failed: %r" % (e,))
            summary, old = None, pair["log"][:-limit]
        with _lock:
            now = get_pair(save_id, a, b)
            if now.get("summary") != pair.get("summary") or now["log"][:len(old)] != old:
                return                             # undone or forgotten meanwhile: another time
            if summary is None:
                now["log"] = now["log"][min(len(old), max(0, len(now["log"]) - limit)):]
            else:
                if not now.get("summary"):
                    now["since"] = min(line.get("t") or 0 for line in old)
                now.update(summary=summary, log=now["log"][len(old):])
            put_pair(save_id, a, b, now)
    finally:
        with _lock:
            _shortening.discard(key)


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
        "{rules}"
        "Write the thought in {lang}.\n"
        "Answer ONLY with a JSON object with these keys:\n"
        '  "thought": the thought,\n'
        '  "mood": {name}\'s mood, one of: {moods}.'
    ).format(name=name, lang=language, rules=NO_ROMANCE_EVER, moods=", ".join(_moods(req.get("romance"))))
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


def parse_thought(text, romance=False):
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
        thought, mood = _plain_words(text.strip(), cleaned, data), "fine"
    else:
        thought = _value_words(data.get("thought") or data.get("reply") or data.get("text"))
        mood = str(data.get("mood") or "fine").strip().lower()
    thought = thought.strip().strip('"\u201c\u201d\u00ab\u00bb').strip()
    return {"thought": thought, "mood": mood if mood in _moods(romance) else "fine"}


def think(req):
    """SIM-019, from a background thread: {"ok", "thought", "mood"} or {"ok": False, "error"}."""
    s = settings.load()
    provs = providers_from_settings(s)
    save_id = req.get("save_id", "default")
    sim_id = (req.get("sim") or {}).get("id")
    messages = build_thought_messages(req, _or({}, get_notes, save_id), _or([], recent_talks, save_id, sim_id),
                                      _or([], get_thoughts, save_id, sim_id), language=s.get("language") or "English")
    try:
        text, used = CHAIN.complete(provs, messages, usable=lambda x: _has_words(parse_thought(x)["thought"]))
    except ProviderError as e:
        return {"ok": False, "error": str(e)}
    out = parse_thought(text, req.get("romance"))
    try:
        add_thought(save_id, sim_id, out["thought"])
    except Exception as e:
        core.log_error("thought not remembered: %r" % (e,))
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
    pair = _or(None, get_pair, save_id, a, b)
    said = (req.get("message") or "").strip()
    messages = build_messages(req, pair or {}, _or({}, get_notes, save_id), language=s.get("language") or "English",
                              thoughts=_or([], get_thoughts, save_id, b))
    try:
        text, used = CHAIN.complete(provs, messages, usable=lambda x: _has_words(parse_reply(x, said=said)["reply"]))
    except ProviderError as e:
        return {"ok": False, "error": str(e)}
    out = parse_reply(text, req.get("romance"), said)
    actor_line = said or out["actor_line"]
    out.update({"ok": True, "provider": used, "actor_line": actor_line})
    lines = [{"who": an, "text": actor_line}] if actor_line else []
    lines.append({"who": tn, "text": out["reply"], "mood": out["mood"]})
    try:
        limit = max(12, int(s.get("memory_lines") or 30))
    except ValueError:
        limit = 30
    try:                                               # whatever goes wrong, the player sees the answer
        _add_lines(save_id, a, b, lines)
        _shorten(provs, save_id, a, b, an, tn, limit)
    except Exception as e:
        core.log_error("conversation not remembered: %r" % (e,))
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
