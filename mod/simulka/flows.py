# -*- coding: utf-8 -*-
# Simulka AI: what happens after the player clicks a menu option.
# Python 3.7 compatible (The Sims 4's Python).
import base64
import os
import random
import time

from simulka import ai, core, game, settings, version
from simulka.texts import t

GEMINI_URL = "aistudio.google.com/apikey"
GROQ_URL = "console.groq.com/keys"
ZAI_URL = "z.ai/manage-apikey/apikey-list"
GIGACHAT_URL = "developers.sber.ru/studio"
KEY_PAGES = {"gemini": ("Gemini", GEMINI_URL), "groq": ("Groq", GROQ_URL), "zai": ("Z.ai", ZAI_URL),
             "gigachat": ("GigaChat", GIGACHAT_URL)}
STYLES = ["joke", "flirt", "compliment", "deep", "gossip", "comfort", "argue", "ask",
          "weather", "interests", "hobbies", "dreams"]


def has_ai():
    """A key is set or the free server is on. (Ollama only ever backs them up.)"""
    s = settings.load()
    return (any(settings.key_looks_set(s.get(k + "_key")) for k in KEY_PAGES)
            or settings.is_yes(s.get("use_free_server", "no")))


def _names(actor_info, target_info):
    return {"actor": actor_info.first_name, "target": target_info.first_name}


# ----------------------------------------------------------------- talking

def start_talk(actor_info, target_info, nearby=True):
    if not has_ai():
        return need_key(actor_info)
    n = _names(actor_info, target_info)
    game.ask_text(t("talk_title", **n), t("talk_prompt", **n),
                  lambda text: send(actor_info, target_info, "talk", text, nearby),
                  ok=t("send"), cancel=t("cancel"), sim_info=target_info, height=TALK_BOX_HEIGHT)


def start_quick(actor_info, target_info, nearby=True):
    if not has_ai():
        return need_key(actor_info)
    n = _names(actor_info, target_info)
    styles = [s for s in STYLES if s != "flirt" or game.can_flirt(actor_info, target_info)]   # SIM-033
    options = [(t("style_" + style),
                (lambda s=style: send(actor_info, target_info, s, "", nearby))) for style in styles]
    game.show_choices(t("quick_title"), t("quick_text", **n), options, cancel=t("cancel"),
                      sim_info=target_info)


def send(actor_info, target_info, style, message, nearby=True, on_done=None):
    """Ask the AI in the background; shows the reply when it's ready, if the same save is loaded then.
    on_done(actor_info, target_info, resp): shows it in another way.
    False if nothing was sent, because these two may not flirt (SIM-055); the player is told why."""
    request = game.chat_request(actor_info, target_info, style=style, message=message, nearby=nearby)
    if style == "flirt" and not request["romance"]:
        game.notify(t("name"), t("no_flirting", **_names(actor_info, target_info)), sim_info=target_info)
        return False

    def done(resp):
        sims = game.sims_to_show(request["save_id"], actor_info, target_info)   # SIM-049
        if sims is None:
            return
        if on_done is not None:
            on_done(sims[0], sims[1], resp)
        else:
            show_reply(sims[0], sims[1], resp, nearby)

    game.run_in_background(lambda: ai.chat(request), done)
    return True


TALK_BOX_HEIGHT = 120   # pixels added to one line: a box for a few lines of text
NOTE_BOX_HEIGHT = 60


def gesture_line(target_info, resp, nearby=True):
    action = resp.get("action", "none")
    if not nearby or not action or action == "none":
        return ""
    return t("wants", name=target_info.first_name, action=t("action_" + action))


def post_to_wall(actor_info, target_info, resp, nearby=True):
    """Both lines also go to the notification wall (top right), each with the speaker's portrait.
    The answer has a button to go on talking (SIM-058)."""
    if resp.get("actor_line"):
        game.notify(game.full_name(actor_info), resp["actor_line"], sim_info=actor_info, speech=True)
    text = resp.get("reply", "...")
    gesture = gesture_line(target_info, resp, nearby)
    if gesture:
        text += "\n" + gesture
    game.notify(game.full_name(target_info), text, sim_info=target_info, speech=True, owner=actor_info,
                button=(t("text_reply"), lambda: talk_again(actor_info, target_info, nearby)))


def talk_again(actor_info, target_info, nearby=True):
    """SIM-058: the Reply button on a spoken answer: the Talk box for the same two Sims, whoever the
    player controls now. The message can be old. Not if another game was loaded since: the text would
    end up in that game's memory. Not if one of them has left: the menu couldn't offer Talk either.
    nearby=False (only the chat command, for a Sim who is elsewhere) goes on in the same way."""
    for sim_info in (target_info, actor_info):
        if not game.in_loaded_game(sim_info) or (nearby and game.sim_instance(sim_info) is None):
            game.notify(t("name"), t("talk_not_here", name=sim_info.first_name))
            return
    start_talk(actor_info, target_info, nearby)


def show_bubbles(actor_info, target_info, resp, nearby=True):
    """SIM-007: each line also in a speech bubble above the Sim who says it (when they're here)."""
    if not nearby:
        return
    if resp.get("actor_line"):
        game.show_bubble(actor_info, resp["actor_line"], "speech")
    game.show_bubble(target_info, resp.get("reply", "..."), "speech")


def show_reply(actor_info, target_info, resp, nearby=True):
    """SIM-038: only bubbles and the top-right corner. A window in the middle would cover the
    bubbles and use up their time on screen. Errors still get a window."""
    if not resp.get("ok"):
        game.show_ok(t("error_title"), t("no_answer", target=target_info.first_name,
                                         error=resp.get("error", "?")), ok=t("ok"))
        return
    post_to_wall(actor_info, target_info, resp, nearby)
    show_bubbles(actor_info, target_info, resp, nearby)


# ----------------------------------------------------------------- the phone (SIM-020)

def start_phone(actor_info):
    """Phone > Simulka AI: Text a Sim: pick a contact, then write."""
    if not has_ai():
        return need_key(actor_info)
    contacts = game.contacts(actor_info)
    if not contacts:
        game.notify(t("name"), t("no_contacts", name=actor_info.first_name), sim_info=actor_info)
        return
    game.pick_sim(actor_info, t("contacts_title"), t("contacts_text", name=actor_info.first_name), contacts,
                  lambda target_info: start_text(actor_info, target_info), cancel=t("cancel"))


def start_text(actor_info, target_info):
    n = _names(actor_info, target_info)
    game.ask_text(t("text_title", **n), t("text_prompt", **n),
                  lambda text: send(actor_info, target_info, "talk", text, nearby=False,
                                    on_done=show_text),
                  ok=t("text_send"), cancel=t("cancel"), sim_info=target_info, owner=actor_info,
                  height=TALK_BOX_HEIGHT)


def show_text(actor_info, target_info, resp):
    """Both messages in the top-right corner. The answer has a button to write back."""
    if not resp.get("ok"):
        return show_reply(actor_info, target_info, resp, nearby=False)   # says what went wrong
    if resp.get("actor_line"):
        game.notify(t("text_from", name=game.full_name(actor_info)), resp["actor_line"],
                    sim_info=actor_info, speech=True)
    game.notify(t("text_from", name=game.full_name(target_info)), resp.get("reply", "..."),
                sim_info=target_info, speech=True, owner=actor_info,
                button=(t("text_reply"), lambda: start_text(actor_info, target_info)))


# ----------------------------------------------------------------- thoughts (SIM-019)

# How often thoughts come up by themselves: setting value -> real minutes between them
THOUGHT_EVERY = {"off": None, "sometimes": 15, "often": 6}
THOUGHT_CHOICES = ["off", "sometimes", "often"]
_last_auto = [0.0]


def thought_frequency():
    value = str(settings.load().get("thoughts") or "sometimes").strip().lower()
    return value if value in THOUGHT_EVERY else "sometimes"


def show_thought(sim_info, quiet=False):
    """Ask the AI what the Sim is thinking and show it in the top-right corner with their portrait.
    quiet: thoughts that came up by themselves don't show errors (they're logged)."""
    request = game.thought_request(sim_info)

    def done(resp):
        sims = game.sims_to_show(request["save_id"], sim_info)   # SIM-049
        if sims is None:
            return
        who = sims[0]
        if not resp.get("ok"):
            if quiet:
                core.log_error("thought failed: %s" % resp.get("error"))
            else:
                game.show_ok(t("error_title"), t("no_thought", name=who.first_name,
                                                 error=resp.get("error", "?")), ok=t("ok"))
            return
        game.notify(t("thought_title", name=game.full_name(who)), resp["thought"], sim_info=who)
        game.show_bubble(who, resp["thought"], "thought")   # SIM-034: and in a cloud above the head

    game.run_in_background(lambda: ai.think(request), done)


def start_thought(actor_info, target_info):
    """Menu: Simulka AI > Thoughts, on any Sim."""
    if not has_ai():
        return need_key(actor_info)
    show_thought(target_info)


def start_auto_thoughts():
    """After a lot loads: thoughts of the household's Sims now and then, by themselves."""
    _last_auto[0] = time.time()
    game.start_thought_timer(auto_thought)


def auto_thought():
    """Runs every half hour of game time (never while paused); posts a thought when it's time."""
    minutes = THOUGHT_EVERY[thought_frequency()]
    if minutes is None or not has_ai():
        return
    from simulka import worker
    if worker.has_pending() or time.time() - _last_auto[0] < minutes * 60:
        return
    sims = game.thinkers()
    if not sims:
        return
    _last_auto[0] = time.time()
    show_thought(random.choice(sims), quiet=True)


def save_setting(key, value):
    """True if it was saved; otherwise the player is told that it wasn't."""
    if settings.set_value(key, value):
        return True
    game.show_ok(t("name"), t("setting_not_saved"), ok=t("ok"))
    return False


def set_thoughts(value):
    if not save_setting("thoughts", value):
        return
    game.notify(t("name"), t("thoughts_saved", value=t("thoughts_" + value)))


def ask_thoughts():
    current = thought_frequency()
    options = [(t("thoughts_" + v), (lambda v=v: set_thoughts(v))) for v in THOUGHT_CHOICES]
    game.show_choices(t("thoughts_title"), t("thoughts_pick", value=t("thoughts_" + current)),
                      options, cancel=t("cancel"))


# ----------------------------------------------------------------- how long bubbles stay (SIM-035)

def set_bubble_seconds(value):
    if not save_setting("bubble_seconds", str(value)):
        return
    game.notify(t("name"), t("bubble_time_saved", n=value))


def ask_bubble_seconds():
    options = [(t("seconds", n=n), (lambda n=n: set_bubble_seconds(n))) for n in game.BUBBLE_SECONDS]
    game.show_choices(t("bubble_time_title"), t("bubble_time_pick", n=game.bubble_seconds()),
                      options, cancel=t("cancel"))


# ----------------------------------------------------------------- memory

MAX_NOTES_SHOWN = 6


def _notes_text(notes, n, incomplete=False):
    def listing(items):
        shown = items[-MAX_NOTES_SHOWN:]
        more = len(items) - len(shown)
        return "\n".join(["- " + x for x in shown] + (["..."] if more > 0 else []))
    parts = []
    if notes["sim"]:
        parts.append(t("notes_about", **n) + "\n" + listing(notes["sim"]))
    elif not incomplete:
        parts.append(t("no_notes", **n))
    if notes["world"]:
        parts.append(t("world_notes") + "\n" + listing(notes["world"]))
    if incomplete:
        parts.append(t("memory_unreadable"))
    return "\n\n".join(parts)


NOTES_PER_MESSAGE = 900   # characters; longer lists go out as several messages


def _note_messages(title, items):
    """Split a list of notes into (title, text) messages that each fit the notification."""
    chunks, current = [], []
    for item in items:
        line = "- " + item
        if current and len("\n".join(current + [line])) > NOTES_PER_MESSAGE:
            chunks.append(current)
            current = []
        current.append(line)
    if current:
        chunks.append(current)
    total = len(chunks)
    return [(title if total == 1 else t("part", title=title, n=i + 1, total=total), "\n".join(lines))
            for i, lines in enumerate(chunks)]


def _about(sim_info):
    """What the AI knows from the game, for the player to read: traits (SIM-030), then family and
    close people (SIM-032). Parts for game.lines(), each block followed by a blank line."""
    parts = []
    traits = game.trait_names(sim_info)
    if traits is not None:
        parts += [t("traits_header"), traits, ""]
    people = game.connection_lines(sim_info)
    if people:
        parts += [t("people_header")] + people + [""]
    return parts


def _read_notes(save_id):
    """The notes, and whether some may be missing: the file can't be read right now, or not all
    of this save's memory is there yet."""
    try:
        return ai.get_notes(save_id), ai.is_incomplete(save_id)
    except OSError as e:
        core.log_error("notes can't be read right now: %r" % (e,))
        return {}, True


def show_notes(actor_info, target_info):
    """SIM-018: show a Sim's notes in the blue window at the top right (the notification wall),
    with the Sim's portrait, so the player can read them without opening a menu."""
    n = _names(actor_info, target_info)
    all_notes, incomplete = _read_notes(game.save_id())
    sim_notes = all_notes.get("sims", {}).get(str(target_info.sim_id), [])
    world = all_notes.get("world", [])
    head = _about(target_info)
    if sim_notes:
        for i, (title, text) in enumerate(_note_messages(t("notes_title", **n), sim_notes)):
            game.notify(title, game.lines(*((head if i == 0 else []) + [text])), sim_info=target_info)
        head = []
    if incomplete or not sim_notes:
        hint = t("memory_unreadable") if incomplete else t("no_notes_hint", **n)
        game.notify(t("notes_title", **n), game.lines(*(head + [hint])), sim_info=target_info)
    for title, text in _note_messages(t("world_notes_title"), world):
        game.notify(title, text)


def start_memory(actor_info, target_info):
    """Memory & Notes: on another Sim (notes + your shared conversation) or on your own Sim (notes)."""
    n = _names(actor_info, target_info)
    sid = game.save_id()
    a, b = str(actor_info.sim_id), str(target_info.sim_id)
    on_self = a == b
    all_notes, incomplete = _read_notes(sid)
    notes = {"sim": all_notes.get("sims", {}).get(b, []), "world": all_notes.get("world", [])}

    def reopen():
        start_memory(actor_info, target_info)

    def saved(sim_key, text):
        try:
            ai.add_note(sid, sim_key, text)
        except Exception as e:
            core.log_error("note not saved: %r" % (e,))
            game.notify(t("name"), t("note_not_saved", note=text))
            (note_world if sim_key == "world" else note_sim)(text)   # the text box again, already filled in
            return
        game.notify(t("name"), t("note_saved"))
        reopen()

    def note_sim(initial=""):
        game.ask_text(t("note_title"), t("note_prompt_sim", **n), lambda text: saved(b, text),
                      ok=t("save"), cancel=t("cancel"), initial=initial, sim_info=target_info,
                      height=NOTE_BOX_HEIGHT)

    def note_world(initial=""):
        game.ask_text(t("note_title"), t("note_prompt_world"), lambda text: saved("world", text),
                      ok=t("save"), cancel=t("cancel"), initial=initial, height=NOTE_BOX_HEIGHT)

    def delete(sim_key, question):
        def really():
            try:
                ai.clear_notes(sid, sim_key)
            except Exception as e:
                core.log_error("notes not deleted: %r" % (e,))
                game.notify(t("name"), t("notes_not_deleted"))
                return
            game.notify(t("name"), t("notes_deleted"))
            reopen()
        game.show_ok_cancel(t("name"), question, t("delete_yes"), t("cancel"), on_ok=really)

    def undo():
        try:
            message = "undone" if ai.undo_pair(sid, a, b) else "nothing_undo"
        except OSError as e:
            core.log_error("undo failed: %r" % (e,))
            message = "memory_unreadable"
        game.notify(t("name"), t(message))

    def forget():
        def really():
            try:
                message = "forgotten" if ai.reset_pair(sid, a, b) else "nothing_forget"
            except OSError as e:
                core.log_error("conversation not forgotten: %r" % (e,))
                message = "memory_unreadable"
            game.notify(t("name"), t(message))
        game.show_ok_cancel(t("name"), t("forget_confirm", **n), t("forget_yes"), t("cancel"), on_ok=really)

    options = [(t("note_about", **n), note_sim), (t("note_world"), note_world)]
    if not on_self:
        options += [(t("undo"), undo), (t("forget"), forget)]
    if notes["sim"]:
        options.append((t("delete_notes", **n), lambda: delete(b, t("delete_notes_confirm", **n))))
    if notes["world"]:
        options.append((t("delete_world"), lambda: delete("world", t("delete_world_confirm"))))
    intro = t("memory_text_self", **n) if on_self else t("memory_text", **n)
    text = game.lines(*([intro, ""] + _about(target_info) + [_notes_text(notes, n, incomplete)]))
    game.show_choices(t("memory_title"), text, options,
                      cancel=t("close"), sim_info=target_info)


# ----------------------------------------------------------------- settings

def start_settings(actor_info=None):
    s = settings.load()
    order = " > ".join(p["name"] for p in ai.providers_from_settings(s)) or "-"
    game.show_choices(t("settings_title"), t("settings_text", order=order, language=s.get("language"),
                                                      thoughts=t("thoughts_" + thought_frequency()),
                                                      bubbles=game.bubble_seconds(), version=version.label()),
                      [(t("set_gemini"), lambda: ask_key("gemini")),
                       (t("set_groq"), lambda: ask_key("groq")),
                       (t("set_zai"), lambda: ask_key("zai")),
                       (t("set_gigachat"), lambda: ask_key("gigachat")),
                       (t("free_turn_off") if settings.is_yes(s.get("use_free_server", "no"))
                        else t("free_turn_on"), toggle_free_server),
                       (t("set_language"), ask_language),
                       (t("set_thoughts"), ask_thoughts),
                       (t("set_bubble_time"), ask_bubble_seconds),
                       (t("check"), check_connection),
                       (t("how_key"), lambda: game.show_ok(t("name"), t("how_text"), ok=t("ok")))],
                      cancel=t("close"))


def need_key(actor_info=None):
    game.show_choices(t("need_key_title"), t("need_key_text"),
                      [(t("set_gemini"), lambda: ask_key("gemini")),
                       (t("set_zai"), lambda: ask_key("zai")),
                       (t("free_turn_on"), toggle_free_server)],
                      cancel=t("close"))


def toggle_free_server():
    on = not settings.is_yes(settings.load().get("use_free_server", "no"))
    if not save_setting("use_free_server", "yes" if on else "no"):
        return
    ai.CHAIN.cooldown_until.clear()
    game.notify(t("name"), t("free_on") if on else t("free_off"))
    if on:
        check_connection()


def _gigachat_key(key):
    """The authorization key, or "" when it's something else from the same page (an ID or a secret).
    The real one is Base64 for "client ID:client secret"."""
    if key.lower().startswith("basic"):
        key = key[len("basic"):]
    try:
        return key if b":" in base64.b64decode(key, validate=True) else ""
    except ValueError:
        return ""


def ask_key(which):
    name, url = KEY_PAGES[which]

    def save(text):
        key = "".join(text.split()).strip('"\'')
        if which == "gigachat":
            key = _gigachat_key(key)
        if not settings.key_looks_set(key):
            game.show_ok(t("key_title", name=name),
                         t("key_bad_gigachat" if which == "gigachat" else "key_bad", url=url), ok=t("ok"))
            return
        if not save_setting(which + "_key", key):
            return
        ai.CHAIN.cooldown_until.clear()
        game.notify(t("name"), t("key_saved", name=name))
        check_connection()

    game.ask_text(t("key_title", name=name), t("key_prompt", name=name, url=url), save,
                  ok=t("save"), cancel=t("cancel"), max_length=200)


# (value saved in the settings and used in the AI prompt, button label)
LANGUAGES = [("English", "English"), ("Russian", "Русский (Russian)")]


def set_language(value):
    if not save_setting("language", value):
        return
    game.notify(t("name"), t("lang_saved", language=value))


def ask_language():
    current = settings.load().get("language") or "English"
    options = [(label, (lambda v=value: set_language(v))) for value, label in LANGUAGES]
    game.show_choices(t("lang_title"), t("lang_pick", language=current), options, cancel=t("cancel"))


def check_connection():
    caps = ai.capabilities()
    if caps["secure"] != "ok" or caps["web"] != "ok":
        core.log_error("capabilities: %r" % (caps,))
    game.notify(t("name"), t("checking"))

    def done(resp):
        lines = [resp.get("info") or resp.get("error") or "?", "", t("name") + " " + version.label()]
        if caps["secure"] != "ok":
            lines.append("Secure connections: %s" % caps["secure"])
        game.show_ok(t("check_title"), "\n".join(lines), ok=t("ok"))

    game.run_in_background(ai.test_connection, done)


def announce_version():
    """After a lot loads: notices about the old SimChatter mod, then (once per version) which
    version is running."""
    try:
        from simulka import migrate
        if migrate.take_notice():
            game.notify(t("name"), t("migrated"))
        if migrate.take_notice(core.MOVED_MARKER):
            game.notify(t("name"), t("moved_data"))
        if migrate.old_mod_still_installed():
            game.notify(t("name"), t("old_mod_installed"))
    except Exception as e:
        core.log_error("SimChatter check failed: %r" % (e,))
    path = os.path.join(core.data_dir(), "version.txt")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            seen = fh.read().strip()
    except (IOError, OSError):
        seen = ""
    if seen == version.label():
        return
    game.notify(t("name"), t("loaded", version=version.label()))
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(version.label())
    except (IOError, OSError) as e:
        core.log_error("can't save version.txt: %r" % (e,))
