# -*- coding: utf-8 -*-
# Simulka cheat-console commands: a backup for the click menu.
# Ctrl+Shift+C, then e.g.  chat Mia Hi there!   or   chat.settings
# Python 3.7 compatible (The Sims 4's Python).
import sims4.commands

from simulka import ai, core, flows, game, interactions, settings

HELP = (
    "Simulka AI: click a Sim and choose Simulka AI in the menu.\n"
    "Console backup:\n"
    "  chat <Name> <what your Sim says>\n"
    "  chat.joke|flirt|compliment|deep|gossip|comfort|argue|ask|weather|interests|hobbies|dreams <Name>\n"
    "  chat.settings   chat.status   chat.test   chat.menu (re-add the menu)"
)


def _out(connection):
    out = sims4.commands.CheatOutput(connection)

    def say(text):
        try:
            for line in str(text).split("\n"):
                out(line)
        except Exception:
            pass
    return say


def _resolve(args, output):
    actor = game.active_sim_info()
    if actor is None:
        output("Simulka AI: no active Sim. Load a household first.")
        return None
    if not args:
        output(HELP)
        return None
    cands = game.candidate_sims(exclude_id=actor.sim_id)
    target, rest, _ = core.match_sim(list(args), cands)
    if target is None:
        near = [("%s %s" % (c["first"], c["last"])).strip() for c in cands if c["nearby"]]
        output("Simulka AI: I don't know a Sim called '%s'. Nearby: %s" % (args[0], ", ".join(near) or "nobody"))
        return None
    return actor, target, rest


def start_chat(args, style, connection):
    output = _out(connection)
    try:
        if not flows.has_ai():
            flows.need_key(game.active_sim_info())
            return
        resolved = _resolve(args, output)
        if resolved is None:
            return
        actor, target, rest = resolved
        message = " ".join(rest).strip()
        if style == "talk" and not message:
            flows.start_talk(actor, target["sim_info"], nearby=target["nearby"])
            return
        if flows.send(actor, target["sim_info"], style, message, nearby=target["nearby"]):
            output("Simulka AI: %s is thinking..." % target["first"])
    except Exception as e:
        core.log_error("chat command failed: %r" % (e,))
        output("Simulka AI error: %r" % (e,))


@sims4.commands.Command("chat", command_type=sims4.commands.CommandType.Live)
def chat_cmd(*args, _connection=None):
    start_chat(args, "talk", _connection)


def _register_style(style):
    @sims4.commands.Command("chat." + style, command_type=sims4.commands.CommandType.Live)
    def _cmd(*args, _connection=None):
        start_chat(args, style, _connection)
    return _cmd


for _style in flows.STYLES:
    _register_style(_style)


@sims4.commands.Command("chat.help", command_type=sims4.commands.CommandType.Live)
def chat_help(_connection=None):
    _out(_connection)(HELP)


@sims4.commands.Command("chat.settings", command_type=sims4.commands.CommandType.Live)
def chat_settings(_connection=None):
    flows.start_settings(game.active_sim_info())


@sims4.commands.Command("chat.test", command_type=sims4.commands.CommandType.Live)
def chat_test(_connection=None):
    flows.check_connection()


@sims4.commands.Command("chat.menu", command_type=sims4.commands.CommandType.Live)
def chat_menu(_connection=None):
    output = _out(_connection)
    try:
        ok = interactions.install()
        output("Simulka AI: menu %s." % ("added" if ok else "could not be added; see errors.log"))
    except Exception as e:
        core.log_error("chat.menu failed: %r" % (e,))
        output("Simulka AI: menu could not be added (%r)" % (e,))


@sims4.commands.Command("chat.status", command_type=sims4.commands.CommandType.Live)
def chat_status(_connection=None):
    output = _out(_connection)
    s = settings.load()
    caps = ai.capabilities()
    from simulka import version
    output("Simulka AI version: " + version.label())
    output("Simulka AI folder: " + core.mod_dir())
    output("Keys and memories: " + core.data_dir())
    output("Internet from the game: %s | secure connections: %s%s | background: %s" % (
        caps["web"], caps["secure"], " (%s)" % caps["secure_method"] if caps.get("secure_method") else "",
        caps["background"]))
    output("Menu installed: %s" % ("yes" if interactions._wrapper else "no (type chat.menu)"))
    provs = ai.providers_from_settings(s)
    if not provs:
        output("No AI chosen yet: click your Sim > Simulka AI > Settings")
    for p in ai.CHAIN.status(provs):
        state = "paused %ds (%s)" % (p["paused_for"], p["last_error"]) if p["paused_for"] else "ready"
        output("  %s [%s]: %s, used today: %s" % (p["name"], p["model"], state, p["used_today"]))
    output("Language: %s" % s.get("language"))


# --------------------------------------------------------------------------
# Bubbles above a Sim's head (SIM-007 / SIM-034)
# --------------------------------------------------------------------------

@sims4.commands.Command("simulka.bubble_ack", command_type=sims4.commands.CommandType.Live)
def bubble_ack_cmd(sim_id="", _connection=None):
    """Sent by our UI movie (PostServerCommand) when a bubble is on screen. Not for players."""
    game.bubble_ack(sim_id)


@sims4.commands.Command("simulka.ui_hello", command_type=sims4.commands.CommandType.Live)
def ui_hello_cmd(what="", sim_id="", _connection=None):
    """Sent by our UI movie when the game has loaded it. Not for players."""
    game.ui_hello(what, sim_id)


@sims4.commands.Command("simulka.bubbletest", command_type=sims4.commands.CommandType.Live)
def bubbletest_cmd(*args, _connection=None):
    """simulka.bubbletest [speech|thought] [text...]: a bubble above the active Sim, for testing."""
    output = _out(_connection)
    try:
        sim_info = game.active_sim_info()
        if sim_info is None:
            output("Simulka AI: no active Sim. Load a household first.")
            return
        parts = list(args)
        kind = parts.pop(0) if parts and parts[0] in ("speech", "thought") else "speech"
        text = " ".join(parts) or "Sul sul! Привет!"
        game.show_bubble(sim_info, text, kind=kind, force=True,
                         fallback=lambda: output("Simulka AI: no bubble (the game's interface didn't confirm it). "
                                                 "Details are in SimulkaData/errors.log"))
        output("Simulka AI: %s bubble asked for %s" % (kind, game.full_name(sim_info)))
    except Exception as e:
        core.log_error("bubbletest failed: %r" % (e,))
        output("Simulka AI: bubble test failed: %r" % (e,))
