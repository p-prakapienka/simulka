# -*- coding: utf-8 -*-
# Simulka: the options in the menu you get when you click a Sim.
#
# Built without game tuning files: the interaction classes are made in Python
# after a lot has loaded, and added to the Sims' menus by wrapping the game's
# super_affordances() method. Approach learned from the TTRPG mod
# (github.com/monjar/sims4-ttrpg-mod, docs/dev-guide.md), which tested it in
# the current game:
#   * use SuperInteraction with immediate=True (ImmediateSuperInteraction never
#     shows in menus), set guid64 and INSTANCE_SUBCLASSES_ONLY = False
#   * wrap super_affordances on the base class and return a tuple
#   * do it after the zone has loaded
# Python 3.7 compatible (The Sims 4's Python).
from simulka import core, flows, game, texts

_classes = []
_wrapper = []


def _build_classes():
    if _classes:
        return _classes
    from event_testing.results import TestResult
    from interactions.base.super_interaction import SuperInteraction
    from interactions.context import InteractionContext
    from sims4.localization import LocalizationHelperTuning
    from sims4.utils import classproperty

    class SimulkaInteraction(SuperInteraction):
        INSTANCE_SUBCLASSES_ONLY = False
        allow_autonomous = False
        allow_user_directed = True
        guid64 = 0x53696D756C6B6100  # "Simulka" + number; overridden below, each must be unique
        MENU_KEY = ""
        ON_SELF = False      # True: only on the Sim you control; None: on every Sim
        HUMANS_ONLY = True

        @classproperty
        def immediate(cls):
            return True

        @classmethod
        def get_name(cls, *args, **kwargs):
            return LocalizationHelperTuning.get_raw_text(texts.t(cls.MENU_KEY))

        @classmethod
        def _test(cls, target, context, **kwargs):
            try:
                if context is None or context.source == InteractionContext.SOURCE_AUTONOMY:
                    return TestResult(False, "Simulka: player only")
                actor = context.sim
                if actor is None or target is None or not getattr(target, "is_sim", False):
                    return TestResult(False, "Simulka: not a Sim")
                same = target is actor or target.sim_info is actor.sim_info
                if cls.ON_SELF is not None and same != cls.ON_SELF:
                    return TestResult(False, "Simulka: wrong target")
                if cls.HUMANS_ONLY and not (game.is_human(actor.sim_info) and game.is_human(target.sim_info)):
                    return TestResult(False, "Simulka: humans only")
                return TestResult.TRUE
            except Exception as e:
                core.log_error("menu test failed: %r" % (e,))
                return TestResult(False, "Simulka: error")

        def _run_interaction_gen(self, timeline):
            try:
                self.simulka_open(self.sim.sim_info, self.target.sim_info)
            except Exception as e:
                core.log_error("menu option failed: %r" % (e,))
            return True

        def simulka_open(self, actor_info, target_info):
            pass

    class SimulkaTalk(SimulkaInteraction):
        guid64 = 0x53696D756C6B6101
        MENU_KEY = "menu_talk"

        def simulka_open(self, actor_info, target_info):
            flows.start_talk(actor_info, target_info)

    class SimulkaQuick(SimulkaInteraction):
        guid64 = 0x53696D756C6B6102
        MENU_KEY = "menu_quick"

        def simulka_open(self, actor_info, target_info):
            flows.start_quick(actor_info, target_info)

    class SimulkaMemory(SimulkaInteraction):
        guid64 = 0x53696D756C6B6103
        MENU_KEY = "menu_memory"
        ON_SELF = None   # notes are useful about any Sim, including the one you control

        def simulka_open(self, actor_info, target_info):
            flows.start_memory(actor_info, target_info)

    class SimulkaNotes(SimulkaInteraction):
        guid64 = 0x53696D756C6B6105
        MENU_KEY = "menu_notes"
        ON_SELF = None   # SIM-018: read the notes in the blue window, on any Sim

        def simulka_open(self, actor_info, target_info):
            flows.show_notes(actor_info, target_info)

    class SimulkaThoughts(SimulkaInteraction):
        guid64 = 0x53696D756C6B6106
        MENU_KEY = "menu_thoughts"
        ON_SELF = None   # SIM-019: what any Sim is thinking, your own included

        @classmethod
        def _test(cls, target, context, **kwargs):
            result = super()._test(target, context, **kwargs)
            if result and not game.can_think(target.sim_info):
                return TestResult(False, "Simulka: too young to think out loud")
            return result

        def simulka_open(self, actor_info, target_info):
            flows.start_thought(actor_info, target_info)

    class SimulkaSettings(SimulkaInteraction):
        guid64 = 0x53696D756C6B6104
        MENU_KEY = "menu_settings"
        ON_SELF = True
        HUMANS_ONLY = False

        def simulka_open(self, actor_info, target_info):
            flows.start_settings(actor_info)

    _classes.extend([SimulkaTalk, SimulkaQuick, SimulkaThoughts, SimulkaMemory, SimulkaNotes, SimulkaSettings])
    return _classes


def _affordance_owner():
    """The class whose super_affordances() a Sim's menu ends up calling."""
    from objects.game_object import GameObject
    # Sim.super_affordances calls super(GameObject, ...), so skip GameObject itself.
    for cls in GameObject.__mro__[1:]:
        if "super_affordances" in cls.__dict__:
            return cls
    return None


def install():
    """Add Simulka to Sims' menus. Safe to call more than once."""
    classes = tuple(_build_classes())
    owner = _affordance_owner()
    if owner is None:
        core.log_error("menu: super_affordances not found")
        return False
    current = owner.__dict__["super_affordances"]
    if _wrapper and current is _wrapper[0]:
        return True
    original = current
    from sims4.utils import flexmethod

    @flexmethod
    def super_affordances(cls, inst, *args, **kwargs):
        try:
            result = tuple(original.__get__(inst, cls)(*args, **kwargs))
        except TypeError:
            result = tuple(original(inst if inst is not None else cls, *args, **kwargs))
        if inst is not None and getattr(inst, "is_sim", False):
            result += classes
        return result

    setattr(owner, "super_affordances", super_affordances)
    del _wrapper[:]
    _wrapper.append(super_affordances)
    return True


def _install_zone_hook():
    try:
        from zone import Zone
        original = Zone.on_loading_screen_animation_finished

        def on_loading_screen_animation_finished(zone_self, *args, **kwargs):
            result = original(zone_self, *args, **kwargs)
            try:
                install()
            except Exception as e:
                core.log_error("menu install failed: %r" % (e,))
            try:
                game.install_save_hook()
            except Exception as e:
                core.log_error("save hook failed: %r" % (e,))
            try:
                game.save_id()   # SIM-042: know the save before Sims travel or move house
            except Exception as e:
                core.log_error("could not note the save: %r" % (e,))
            try:
                from simulka import flows
                flows.announce_version()
            except Exception as e:
                core.log_error("version notice failed: %r" % (e,))
            try:
                flows.start_auto_thoughts()   # SIM-019
            except Exception as e:
                core.log_error("thoughts timer failed: %r" % (e,))
            return result

        Zone.on_loading_screen_animation_finished = on_loading_screen_animation_finished
    except Exception as e:
        core.log_error("zone hook failed: %r" % (e,))


_install_zone_hook()
