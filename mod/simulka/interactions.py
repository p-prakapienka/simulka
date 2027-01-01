# -*- coding: utf-8 -*-
# Simulka: the options in the menu you get when you click a Sim, and the one in the phone.
#
# The interaction classes are made in Python, without game tuning files,
# after a lot has loaded, and added to the Sims' menus by wrapping the game's
# super_affordances() method. Only the group they sit in is a game file: Simulka_Menu.package. Approach learned from the TTRPG mod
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
_phone_class = []
_phone_wrapper = []
_phone_noted = []
_group_noted = []

# SIM-057: the "Simulka AI" group in the menu, one for each language. They come from
# Simulka_Menu.package, made by tools/menu_package.py; the ids must be the same there.
GROUPS = {"en": 0x98FD5D2B6B91921B, "ru": 0x98FD462B6B916B15}


def menu_group():
    """The group our options go into, or None: then they are in the menu one by one, with full names.
    Only a group the game has loaded may be used: the interface can't show one it doesn't know."""
    try:
        import services
        import sims4.resources
        manager = services.get_instance_manager(sims4.resources.Types.PIE_MENU_CATEGORY)
        group = manager.get(GROUPS[texts.language()])
        if group is not None:
            return group
        problem = "not loaded; is Simulka_Menu.package next to Simulka.ts4script?"
    except Exception as e:
        problem = "%r" % (e,)
    if not _group_noted:
        _group_noted.append(True)
        core.log_error("menu: no Simulka AI group, so the options are shown one by one: " + problem)
    return None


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
        IN_GROUP = True      # inside "Simulka AI" in the menu, if that is loaded

        @classproperty
        def immediate(cls):
            return True

        @classmethod
        def get_name(cls, *args, **kwargs):
            name = texts.t(cls.MENU_KEY)
            if cls.IN_GROUP and menu_group() is not None:
                name = name.replace(texts.t("name") + ": ", "", 1)   # the group already says it
            return LocalizationHelperTuning.get_raw_text(name)

        @classmethod
        def get_pie_menu_category(cls, *args, **kwargs):
            return menu_group()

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

    class SimulkaText(SimulkaInteraction):
        guid64 = 0x53696D756C6B6107
        MENU_KEY = "menu_text"
        ON_SELF = True   # SIM-020: only in the phone, which the Sim you control uses
        IN_GROUP = False
        phone_category = None
        phone_notification_tests = None
        phone_notification_control_override = False

        @classmethod
        def get_pie_menu_category(cls, *args, **kwargs):
            return cls.phone_category

        def simulka_open(self, actor_info, target_info):
            flows.start_phone(actor_info)

    _phone_class.append(SimulkaText)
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


# SIM-050: another mod may have wrapped the game's function after us, or replaced it. We can't see which,
# so then ours goes around it once more, and each of our layers leaves out what is there already.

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
            if inst is not None:
                raise   # the same call again; with many layers each would double it
            result = tuple(original(cls, *args, **kwargs))
        if inst is not None and getattr(inst, "is_sim", False):
            result += tuple(c for c in classes if c not in result)
        return result

    setattr(owner, "super_affordances", super_affordances)
    del _wrapper[:]
    _wrapper.append(super_affordances)
    return True


# ----------------------------------------------------------------- the phone (SIM-020)

PHONE_WORDS = ("chat", "text", "call", "talk", "social", "invite")


def phone_category(affordances):
    """The phone app our option goes into: the one with most of the game's own chat, text and call
    options. It must be one the phone already uses: the phone doesn't show options without an app,
    and an app it doesn't know stops the whole phone from opening."""
    scores = {}
    for i, aff in enumerate(affordances):
        try:
            category = aff.get_pie_menu_category()
            if category is None or getattr(category, "guid64", None) is None:
                continue
            name = aff.__name__.lower()
        except Exception:
            continue
        s = scores.setdefault(category.guid64, [0, 0, 0, -i, category])
        s[0] = 1 if getattr(category, "_parent", None) is None else 0   # an app, not a folder in one
        s[1] += any(w in name for w in PHONE_WORDS)
        s[2] += 1
    if not scores:
        return None
    return max(scores.values(), key=lambda s: s[:4])[4]


def _phone_options(sim, context):
    """Our option for the phone of this Sim; nothing if anything is unexpected."""
    try:
        cls = _phone_class[0]
        category = phone_category(list(sim._phone_affordances))
        if category is None:
            if not _phone_noted:
                _phone_noted.append(True)
                core.log_error("phone: no app found to put the text message option in")
            return []
        cls.phone_category = category
        return list(cls.potential_interactions(sim, context))
    except Exception as e:
        core.log_error("phone option failed: %r" % (e,))
        return []


def install_phone():
    """Add "Text a Sim" to the phone. Safe to call more than once."""
    _build_classes()
    from sims.sim import Sim
    original = Sim.potential_phone_interactions
    if _phone_wrapper and original is _phone_wrapper[0]:
        return True

    def potential_phone_interactions(self, context, *args, **kwargs):
        there = False
        for aop in original(self, context, *args, **kwargs):
            there = there or getattr(aop, "affordance", None) is _phone_class[0]
            yield aop
        if not there:
            for aop in _phone_options(self, context):
                yield aop

    Sim.potential_phone_interactions = potential_phone_interactions
    del _phone_wrapper[:]
    _phone_wrapper.append(potential_phone_interactions)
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
                install_phone()
            except Exception as e:
                core.log_error("phone install failed: %r" % (e,))
            try:
                game.install_save_hook()
            except Exception as e:
                core.log_error("save hook failed: %r" % (e,))
            try:
                game.save_id()   # SIM-042: know the save before Sims travel or move house
            except Exception as e:
                core.log_error("could not note the save: %r" % (e,))
            try:
                game.resume_polling()   # SIM-049: answers that were on their way
            except Exception as e:
                core.log_error("answers timer failed: %r" % (e,))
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
