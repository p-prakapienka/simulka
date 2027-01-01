# Simulka: everything that talks to The Sims 4's own Python API.
# Game modules are imported inside functions (importing them while the mod
# loads can crash the game). Every lookup is wrapped, so a game patch that
# renames something only loses that one piece of context.
# Python 3.7 compatible (The Sims 4's Python).
import re
import time

from simulka import core, worker

WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

_PREFIXES = ("trait_", "Trait_", "Mood_", "mood_", "Buff_", "buff_", "career_Adult_",
             "career_Teen_", "career_", "Career_", "Aspiration_", "aspiration_",
             "RelationshipBit_", "relationshipBit_", "romantic-", "friendship-", "Region_",
             "region_")


def clean_name(raw):
    """trait_HotHeaded -> Hot Headed, Mood_Happy -> Happy."""
    name = str(raw)
    for p in _PREFIXES:
        if name.startswith(p):
            name = name[len(p):]
            break
    name = name.replace("_", " ").replace("-", " ")
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)
    return re.sub(r"\s+", " ", name).strip()


def _try(fn, default=None):
    try:
        value = fn()
        return default if value is None else value
    except Exception:
        return default


# --------------------------------------------------------------------------
# Sims
# --------------------------------------------------------------------------

def full_name(sim_info):
    return ("%s %s" % (sim_info.first_name, sim_info.last_name)).strip()


def active_sim_info():
    import services
    return services.active_sim_info()


def sim_instance(sim_info):
    return _try(lambda: sim_info.get_sim_instance())


def in_loaded_game(sim_info):
    """Does this Sim belong to the game that is loaded now? The game keeps the same object while Sims
    travel and when it is saved (Save As too), and makes new ones when a save is loaded.
    No if that can't be found out."""
    try:
        import services
        return services.sim_info_manager().get(sim_info.sim_id) is sim_info
    except Exception as e:
        core.log_error("can't tell if a Sim is in this game: %r" % (e,))
        return False


def sims_to_show(save_key, *sim_infos):
    """SIM-049: an answer for these Sims arrives, asked for in the game with this memory key. The Sims
    to show it with, or None if it belongs to another save than the one loaded now.
    The same objects mean the same game, also after "Save As". If the game made new ones (the save was
    loaded again), the key must be the same, and the Sims are looked up again. One who has left the
    game meanwhile stays as they were, also if nobody else is left."""
    try:
        import services
        manager = services.sim_info_manager()
        now = [manager.get(i.sim_id) for i in sim_infos]
        if any(n is i for n, i in zip(now, sim_infos)):
            return list(sim_infos)
        if _current_key()[0] == save_key:
            return [n if n is not None else i for n, i in zip(now, sim_infos)]
        core.log_error("an answer for save %s came while another game is loaded: not shown" % save_key)
    except Exception as e:
        core.log_error("can't tell which save an answer is for, so it's not shown: %r" % (e,))
    return None


def is_human(sim_info):
    return bool(_try(lambda: sim_info.is_human, True))


def candidate_sims(exclude_id=None):
    """Every Sim in the save, flagged nearby when they're on the current lot."""
    import services
    out = []
    seen = set()
    manager = services.sim_info_manager()
    nearby_ids = set(_try(lambda: [s.sim_info.sim_id for s in manager.instanced_sims_gen()], []))
    active_household = _try(lambda: services.active_household_id())
    for si in _try(lambda: list(manager.get_all()), []):
        sid = _try(lambda: si.sim_id)
        if sid is None or sid in seen or sid == exclude_id:
            continue
        seen.add(sid)
        out.append({
            "first": _try(lambda: si.first_name, ""),
            "last": _try(lambda: si.last_name, ""),
            "nearby": sid in nearby_ids,
            "home": _try(lambda: si.household_id == active_household, False),
            "sim_info": si,
        })
    return out


def _trait_objects(sim_info):
    traits = _try(lambda: list(sim_info.trait_tracker.personality_traits), [])
    if not traits:
        traits = [t for t in _try(lambda: list(sim_info.get_traits()), [])
                  if "PERSONALITY" in str(_try(lambda: t.trait_type, ""))]
    return traits[:8]


def _traits(sim_info):
    return [clean_name(t.__name__) for t in _trait_objects(sim_info)]


def trait_names(sim_info):
    """The Sim's personality traits for the player to read (SIM-030): the game's own names, in the
    game's language, as one localized string the game fills in ("Cheerful, Snob and Hot-Headed").
    Falls back to the plain English names; None if the Sim has no traits."""
    traits = _trait_objects(sim_info)
    if not traits:
        return None
    try:
        from sims4.localization import LocalizationHelperTuning
        names = [n for n in (t.display_name(sim_info) for t in traits) if n is not None]
        if names:
            return LocalizationHelperTuning.get_comma_separated_list(*names)
    except Exception as e:
        core.log_error("trait names failed: %r" % (e,))
    return ", ".join(clean_name(t.__name__) for t in traits)


def _mood(sim_info):
    sim = sim_instance(sim_info)
    for owner in (sim, sim_info):
        mood = _try(lambda: owner.get_mood()) if owner is not None else None
        if mood is not None:
            return clean_name(mood.__name__)
    return ""


def _buffs(sim_info):
    names = []
    for buff in _try(lambda: list(sim_info.Buffs), []):
        if not _try(lambda: buff.visible, True):
            continue
        n = _try(lambda: buff.buff_type.__name__) or _try(lambda: type(buff).__name__)
        if n:
            names.append(clean_name(n))
    return names[:6]


def _career(sim_info):
    careers = _try(lambda: list(sim_info.career_tracker.careers.values()), [])
    out = []
    for c in careers:
        level = _try(lambda: c.user_level) or _try(lambda: c.level)
        out.append("%s%s" % (clean_name(type(c).__name__), " level %s" % level if level else ""))
    return ", ".join(out)


def _aspiration(sim_info):
    a = _try(lambda: sim_info.primary_aspiration)
    return clean_name(a.__name__) if a is not None else ""


def _occult(sim_info):
    o = _try(lambda: sim_info.occult_types)
    name = _try(lambda: o.name, "") if o is not None else ""
    return "" if name in ("", "HUMAN", "None") else clean_name(name.title())


def _people(sim_info, exclude_id=None):
    return "; ".join("%s (%s)" % (c["name"], ", ".join(c["labels"])) for c in connections(sim_info, exclude_id))


def describe(sim_info, exclude_id=None):
    return {
        "id": str(sim_info.sim_id),
        "name": full_name(sim_info),
        "age": clean_name(_try(lambda: sim_info.age.name, "")).lower().replace("youngadult", "young adult"),
        "gender": _try(lambda: sim_info.gender.name, "").lower(),
        "species": _try(lambda: sim_info.species.name, "").lower().replace("human", ""),
        "traits": _traits(sim_info),
        "aspiration": _aspiration(sim_info),
        "mood": _mood(sim_info),
        "buffs": _buffs(sim_info),
        "career": _career(sim_info),
        "occult": _occult(sim_info),
        "household": _try(lambda: sim_info.household.name, ""),
        "people": _try(lambda: _people(sim_info, exclude_id), ""),
    }


def relationship(a_info, b_info):
    import services
    rel = {}
    service = _try(lambda: services.relationship_service())
    if service is None:
        return rel
    try:
        from relationships.global_relationship_tuning import RelationshipGlobalTuning
        track = RelationshipGlobalTuning.REL_INSPECTOR_TRACK
        score = service.get_relationship_score(a_info.sim_id, b_info.sim_id, track)
        if score is not None:
            rel["friendship"] = int(score)
    except Exception:
        pass
    bits = _try(lambda: list(service.get_all_bits(a_info.sim_id, target_sim_id=b_info.sim_id)), [])
    names = []
    for bit in bits:
        n = clean_name(_try(lambda: bit.__name__, ""))
        if n and not n.lower().startswith(("hidden", "has met")):
            names.append(n)
    if names:
        rel["bits"] = names[:8]
    return rel


# ----------------------------------------------------------------- family and relationships

ROMANCE_AGES = ("TEEN", "YOUNGADULT", "ADULT", "ELDER")   # any other age, or one that can't be read: no romance
MAX_CONNECTIONS = 8   # family members and other important people shown per Sim


def _age(sim_info):
    return _try(lambda: sim_info.age.name, "") or ""


def _bit_name(bit):
    return _try(lambda: bit.__name__, "") or ""


def _all_bits(service, a_id, b_id):
    return [b for b in _try(lambda: list(service.get_all_bits(a_id, target_sim_id=b_id)), []) if b is not None]


def _shown_bits(service, a_id, b_id):
    """The relationship labels the player can see between two Sims (Mother, Best Friends, Spouse...)."""
    out = []
    for bit in _all_bits(service, a_id, b_id):
        name = clean_name(_bit_name(bit)).lower()
        if not name or name.startswith(("hidden", "has met")) or not _try(lambda: bit.visible, True):
            continue
        out.append(bit)
    return out


def _is_family_bit(bit):
    return bool(_try(lambda: bit.counts_as_incest, False)) or "family" in _bit_name(bit).lower()


def _is_romantic_bit(bit):
    return any(w in _bit_name(bit).lower() for w in ("romantic", "romance", "married", "spouse", "engaged"))


def are_relatives(a_info, b_info):
    """SIM-033: the game's own rule for 'these two can't be romantic because they are family'.
    Raises if it can't be found out; can_flirt then says no."""
    test = getattr(a_info, "incest_prevention_test", None)
    if test is not None:
        return not test(b_info)
    import services
    bits = services.relationship_service().get_all_bits(a_info.sim_id, target_sim_id=b_info.sim_id)
    return any(_is_family_bit(b) for b in bits if b is not None)


_romance_noted = set()   # problems already in errors.log, so each is logged once


def _note_romance_problem(text):
    if text not in _romance_noted:
        _romance_noted.add(text)
        core.log_error(text)


def old_enough_for_romance(sim_info):
    age = _age(sim_info)
    if not age:
        _note_romance_problem("a Sim's age can't be read: no romance for them")
    return age in ROMANCE_AGES


def can_flirt(a_info, b_info):
    """No flirting with relatives, with children, or between a teen and an adult.
    Also no if that can't be found out. Never raises."""
    try:
        if not (old_enough_for_romance(a_info) and old_enough_for_romance(b_info)):
            return False
        ages = (_age(a_info), _age(b_info))
        if "TEEN" in ages and ages[0] != ages[1]:
            return False
        return not are_relatives(a_info, b_info)
    except Exception as e:
        _note_romance_problem("family check failed, so no romance: %r" % (e,))
        return False


def connections(sim_info, exclude_id=None):
    """SIM-032: the Sim's family and other important people (partner, close friends, enemies),
    family first. Each: {"sim_info", "name", "labels" (plain names for the AI), "bits", "family"}."""
    import services
    service = _try(lambda: services.relationship_service())
    if service is None:
        return []
    try:
        from relationships.global_relationship_tuning import RelationshipGlobalTuning
        track = RelationshipGlobalTuning.REL_INSPECTOR_TRACK
    except Exception:
        track = None
    found = []
    for other in _try(lambda: list(service.get_target_sim_infos(sim_info.sim_id)), []):
        oid = _try(lambda: other.sim_id)
        if other is None or oid in (None, sim_info.sim_id, exclude_id):
            continue
        bits = _shown_bits(service, sim_info.sim_id, oid)
        family = any(_is_family_bit(b) for b in bits)
        romantic = any(_is_romantic_bit(b) for b in bits)
        score = _try(lambda: int(service.get_relationship_score(sim_info.sim_id, oid, track))) if track else None
        if not bits or not (family or romantic or abs(score or 0) >= 40):
            continue   # people they barely know are left out
        rank = 0 if family else 1 if romantic else 2
        found.append((rank, -abs(score or 0), full_name(other), {
            "sim_info": other, "name": full_name(other), "family": family, "bits": bits,
            "labels": [clean_name(_bit_name(b)) for b in bits][:3]}))
    found.sort(key=lambda x: x[:3])
    return [x[3] for x in found[:MAX_CONNECTIONS]]


def connection_lines(sim_info):
    """What the player reads: "Lucas Chen: Brother" per person, labels in the game's language."""
    out = []
    try:
        from sims4.localization import LocalizationHelperTuning as L
    except Exception:
        L = None
    for c in connections(sim_info):
        line = None
        if L is not None:
            try:
                names = [n for n in (b.display_name(sim_info, c["sim_info"]) for b in c["bits"][:3]) if n is not None]
                if names:
                    line = L.get_name_value_pair(raw(c["name"]), L.get_comma_separated_list(*names))
            except Exception as e:
                core.log_error("relationship names failed: %r" % (e,))
        out.append(line if line is not None else "%s: %s" % (c["name"], ", ".join(c["labels"])))
    return out


NO_PHONE_AGES = ("BABY", "INFANT", "TODDLER")


def contacts(sim_info):
    """SIM-020: who this Sim can text: everyone they know who can use a phone. Family first, then
    partners, then the people they feel most strongly about."""
    import services
    service = _try(lambda: services.relationship_service())
    if service is None:
        return []
    try:
        from relationships.global_relationship_tuning import RelationshipGlobalTuning
        track = RelationshipGlobalTuning.REL_INSPECTOR_TRACK
    except Exception:
        track = None
    home = _try(lambda: services.active_household_id())
    found = {}
    for other in _try(lambda: list(service.get_target_sim_infos(sim_info.sim_id)), []):
        oid = _try(lambda: other.sim_id)
        if oid in (None, sim_info.sim_id) or oid in found or not is_human(other) or _age(other) in NO_PHONE_AGES:
            continue
        if _try(lambda: other.is_dead, False) and _try(lambda: other.household_id) != home:
            continue   # ghosts in the player's own household can still text
        bits = _shown_bits(service, sim_info.sim_id, oid)
        rank = 0 if any(_is_family_bit(b) for b in bits) else 1 if any(_is_romantic_bit(b) for b in bits) else 2
        score = _try(lambda: int(service.get_relationship_score(sim_info.sim_id, oid, track)), 0) if track else 0
        found[oid] = (rank, -abs(score), full_name(other), oid, other)
    return [f[4] for f in sorted(found.values(), key=lambda f: f[:4])]


def setting():
    import services
    ctx = {}
    now = _try(lambda: services.time_service().sim_now)
    if now is not None:
        ctx["time"] = _try(lambda: "%02d:%02d" % (now.hour(), now.minute()), "")
        day = _try(lambda: int(now.day()))
        if day is not None and 0 <= day < 7:
            ctx["weekday"] = WEEKDAYS[day]
    zone_id = _try(lambda: services.current_zone_id())
    lot = _try(lambda: services.get_persistence_service().get_zone_proto_buff(zone_id).name, "")
    if lot:
        ctx["location"] = lot
    region = _try(lambda: services.current_region())
    if region is not None:
        ctx["world"] = clean_name(_try(lambda: region.__name__, ""))
    season = _try(lambda: services.season_service().season)
    if season is not None:
        ctx["season"] = clean_name(_try(lambda: season.name, "")).lower()
    return ctx


_last_save = {"id": None, "household": None, "sims": None}   # the game played last, see _current_key


def _all_sim_ids():
    import services
    return [str(i.sim_id) for i in _try(lambda: list(services.sim_info_manager().get_all()), [])
            if getattr(i, "sim_id", None)]


def _is_last_game(household, sims):
    """Is the loaded game the one in _last_save? By its Sims: their ids differ between games, while
    the household changes within one game (Sims move out, the player switches households)."""
    last = _last_save
    if not last["id"]:
        return False
    if last.get("sims") and sims:
        return 2 * len(last["sims"] & sims) >= min(len(last["sims"]), len(sims))
    return bool(household) and last["household"] == household


def _current_key():
    """(memory key, household, Sims) of the loaded game, without changing anything.

    The key is the save slot, or "household_<id>" while a new game has no slot yet. Travel and
    moving house save the game into a temporary slot 0; if the game then reports slot 0, it keeps
    the key it had."""
    import services
    from simulka import ai
    slot = _try(lambda: services.get_persistence_service().get_save_slot_proto_buff().slot_id)
    household = _try(lambda: services.active_household_id(), 0) or 0
    sims = set(_all_sim_ids())
    if slot:
        return str(slot), household, sims
    if _is_last_game(household, sims):
        return str(_last_save["id"]), household, sims
    return ai.UNSAVED_PREFIX + str(household), household, sims


def _remember_game(key, household, sims):
    _last_save.update(id=key, household=household, sims=sims)


def save_id():
    """Which game's memory to use: the save slot, or the household while a new game has no slot yet.
    Also called after every loading screen, so the slot is known before Sims travel or move.

    Saving moves the memory along by itself (see install_save_hook). This also covers a game
    saved while the hook wasn't there: a new game's first save, "Save As", and memory that
    older versions left behind."""
    from simulka import ai
    key, household, sims = _current_key()
    try:
        ai.carry_over_memory(_last_save["id"] if _is_last_game(household, sims) else None, key, household)
        if not key.startswith(ai.UNSAVED_PREFIX):
            ai.adopt_lost_memory(key, sims)
            ai.recover_memory(key, sims)
    except Exception as e:
        core.log_error("could not carry memory over to save %s: %r" % (key, e))
    _remember_game(key, household, sims)
    return key


def _after_save(before, save_game_data):
    from simulka import ai
    key, household, sims = before
    slot = getattr(save_game_data, "slot_id", 0)
    targets = [str(t) for t in (slot, getattr(save_game_data, "auto_save_slot_id", None)) if t]
    if targets:
        ai.follow_save(key, targets, sims)
        key = targets[0]
    _remember_game(key, household, sims)   # slot 0 is the temporary save for travel: still the same game


_save_hooked = []


def install_save_hook():
    """Notes and conversations follow the game into whatever slot it is saved to ("Save",
    "Save As", saving over another game, autosave), at the moment it is saved. Before this,
    they only followed when the notes were opened again before leaving that game.
    Another mod may have wrapped the same function in its own way; ours goes around it."""
    import inspect
    from services.persistence_service import PersistenceService
    original = PersistenceService.save_game_gen
    if _save_hooked or getattr(original, "_simulka", False):
        return True

    def save_game_gen(self, timeline, save_game_data, *args, **kwargs):
        before = None
        try:
            before = _current_key()
        except Exception as e:
            core.log_error("save hook: %r" % (e,))
        result = original(self, timeline, save_game_data, *args, **kwargs)
        if inspect.isgenerator(result) or hasattr(result, "__next__"):
            result = yield from result
        try:
            if before is not None and int(result) == 0:   # SaveGameResult.SUCCESS
                _after_save(before, save_game_data)
        except Exception as e:
            core.log_error("save hook: could not move memory to the new save: %r" % (e,))
        return result

    save_game_gen._simulka = True
    save_game_gen.__wrapped__ = original
    PersistenceService.save_game_gen = save_game_gen
    _save_hooked.append(True)
    return True


def chat_request(actor_info, target_info, style="talk", message="", nearby=True):
    ctx = setting()
    ctx["relationship"] = relationship(actor_info, target_info)
    ctx["nearby"] = nearby
    return {"style": style, "message": message, "save_id": save_id(),
            "actor": describe(actor_info, target_info.sim_id), "target": describe(target_info, actor_info.sim_id),
            "context": ctx, "romance": can_flirt(actor_info, target_info)}


def thought_request(sim_info):
    """SIM-019: what the AI needs to write a Sim's thought."""
    return {"save_id": save_id(), "sim": describe(sim_info), "context": setting(),
            "romance": old_enough_for_romance(sim_info)}


NO_THOUGHTS_AGES = ("BABY", "INFANT")


def can_think(sim_info):
    return is_human(sim_info) and _age(sim_info) not in NO_THOUGHTS_AGES


def thinkers():
    """Sims whose thoughts may come up by themselves: the player's household, on the current lot."""
    import services
    out = []
    household = _try(lambda: services.active_household())
    for si in _try(lambda: list(household.sim_info_gen()), []) if household is not None else []:
        if sim_instance(si) is not None and can_think(si):
            out.append(si)
    if not out:
        active = _try(active_sim_info)
        if active is not None and can_think(active):
            out.append(active)
    return out


# --------------------------------------------------------------------------
# UI: notifications and dialogs
# --------------------------------------------------------------------------

def raw(text):
    from sims4.localization import LocalizationHelperTuning
    return LocalizationHelperTuning.get_raw_text(str(text))


def _factory(text):
    if type(text) is str:
        return lambda *_, **__: raw(text)
    return lambda *_, **__: text   # already a localized string from lines()/trait_names()


def lines(*parts):
    """Join text parts with new lines. Plain text stays plain; if a part is a localized string from
    the game (such as trait_names), the result is one localized string the game fills in."""
    merged = []   # neighbouring plain parts become one ("" makes a blank line)
    for p in parts:
        if p is None:
            continue
        if type(p) is str and merged and type(merged[-1]) is str:
            merged[-1] += "\n" + p
        else:
            merged.append(p)
    if all(type(p) is str for p in merged):
        return merged[0] if merged else ""
    try:
        from sims4.localization import LocalizationHelperTuning
        return LocalizationHelperTuning.get_new_line_separated_strings(
            *[raw(p) if type(p) is str else p for p in merged])
    except Exception as e:
        core.log_error("joining text failed: %r" % (e,))
        return "\n\n".join(p for p in merged if type(p) is str)


def _icon(sim_info):
    if sim_info is None:
        return None
    try:
        from distributor.shared_messages import IconInfoData
        return IconInfoData(obj_instance=sim_instance(sim_info) or sim_info)
    except Exception:
        return None


def _show(dialog, sim_info=None, **kwargs):
    icon = _icon(sim_info)
    if icon is not None:
        try:
            dialog.show_dialog(icon_override=icon, **kwargs)
            return
        except Exception as e:
            core.log_error("dialog with icon failed, retrying without: %r" % (e,))
    dialog.show_dialog(**kwargs)


def notify(title, text, sim_info=None, speech=False, owner=None, button=None):
    """A message on the notification wall (top right). speech=True shows it as the Sim
    speaking, with their portrait - the way the game shows Sims' text messages.
    owner: the Sim the message is for, if not sim_info. button: (label, callback) under the text;
    such a message comes unfolded, because the game hides buttons on folded ones."""
    try:
        from ui.ui_dialog_notification import UiDialogNotification
        extra = {}
        if speech:
            try:
                extra["visual_type"] = UiDialogNotification.UiDialogNotificationVisualType.SPEECH
                extra["information_level"] = UiDialogNotification.UiDialogNotificationLevel.SIM
            except AttributeError:
                extra = {}
        if button:
            try:
                extra["expand_behavior"] = UiDialogNotification.UiDialogNotificationExpandBehavior.FORCE_EXPAND
            except AttributeError:
                pass
        try:
            dialog = UiDialogNotification.TunableFactory().default(
                owner or sim_info or active_sim_info(), text=_factory(text), title=_factory(title), **extra)
        except TypeError:
            dialog = UiDialogNotification.TunableFactory().default(
                owner or sim_info or active_sim_info(), text=_factory(text), title=_factory(title))
        if button:
            _add_button(dialog, *button)
        try:
            _show(dialog, sim_info)
        except Exception as e:
            if not button:
                raise
            core.log_error("message with a button failed, retrying without: %r" % (e,))
            dialog.set_responses(())
            _show(dialog, sim_info)
    except Exception as e:
        core.log_error("notify failed: %r" % (e,))


BUTTON_ID = 2000   # well away from the game's own button ids


def _add_button(dialog, label, callback):
    try:
        from ui.ui_dialog import UiDialogResponse
        dialog.set_responses([UiDialogResponse(
            sort_order=0, dialog_response_id=BUTTON_ID, text=_factory(label),
            ui_request=UiDialogResponse.UiDialogUiRequest.NO_REQUEST)])

        def listener(d):
            if d.response == BUTTON_ID:
                try:
                    callback()
                except Exception as e:
                    core.log_error("message button failed: %r" % (e,))

        dialog.add_listener(listener)
    except Exception as e:
        core.log_error("message button not added: %r" % (e,))   # the message still shows


# --------------------------------------------------------------------------
# Bubbles above a Sim's head (SIM-007 speech, SIM-034 thoughts)
# --------------------------------------------------------------------------
# The game shows its icon balloons with an AddBalloon message to its interface. We send the same
# message with our text in the (otherwise unused) name of its category icon. Simulka_UI.package
# changes the game's SimBalloon element: it spots BUBBLE_MARKER, draws our bubble in the
# balloon's place above the Sim and confirms with the "simulka.bubble_ack" command.
# No confirmation in time (no package, another game version, another mod with the same
# interface file): the fallback runs, and errors.log says what was found. See ui/README.md.

BUBBLE_MARKER = "[SIMULKA:%s]"   # %s is S (speech) or T (thought), S#RRGGBB with a frame colour, then @seconds; the movie looks for exactly this
BUBBLE_DURATION = 6.625          # also how the movie recognises our balloon if its text got lost
BUBBLE_ACK_WAIT_SECONDS = 3.0
BUBBLE_MAX_CHARS = 280
BUBBLE_SECONDS = [5, 7, 10, 15, 20, 30]   # SIM-035: the choices in the settings


# SIM-036: the speech bubble's frame takes the colour of the Sim's emotion, as the game shows it.
# The game keeps its own colours on the interface side only, so these are matched by eye.
MOOD_COLORS = {
    "happy": "3FAE49", "confident": "2F7FD0", "energized": "8CC63F", "flirty": "F0609E",
    "focused": "6A5FC1", "inspired": "1FB5AD", "playful": "A64CC8", "sad": "3A5BA0",
    "angry": "D9372B", "stressed": "E8772E", "tense": "E8772E", "embarrassed": "E3B022",
    "uncomfortable": "C98A3B", "bored": "8A8F98", "dazed": "9AA86A", "scared": "4B3F72",
}


def mood_color(sim_info):
    """RRGGBB for the Sim's current emotion, or "" (plain white frame) for Fine and unknown ones."""
    sim = sim_instance(sim_info)
    for owner in (sim, sim_info):
        mood = _try(lambda: owner.get_mood()) if owner is not None else None
        if mood is not None:
            words = _try(lambda: mood.__name__.lower().split("_"), [])
            return next((MOOD_COLORS[w] for w in words if w in MOOD_COLORS), "")
    return ""


def bubble_seconds():
    """SIM-035: how long a bubble stays, from the settings."""
    from simulka import settings
    try:
        return min(60, max(3, int(float(str(settings.load().get("bubble_seconds")).replace(",", ".")))))
    except (TypeError, ValueError, OverflowError):
        return 7


class _BubbleOwner(object):
    """The game keeps only a weak reference to an alarm's owner, which a plain object() can't have."""


def _put(message, field, value):
    """The game's protobuf assigns a message field with "="; the standard one needs CopyFrom."""
    try:
        setattr(message, field, value)
    except AttributeError:
        getattr(message, field).CopyFrom(value)


def balloon_message(sim_id, text, thought):
    """The game's AddBalloon message with our text. Built here, not by the game's own AddBalloon
    class: that one reads more fields with each game update (build 17 broke on "icon_info")."""
    from protocolbuffers import Sims_pb2, UI_pb2
    message = Sims_pb2.AddBalloon()
    message.sim_id = sim_id
    message.icon_object.manager_id = 0
    message.icon_object.object_id = 0
    message.type = Sims_pb2.AddBalloon.THOUGHT_TYPE if thought else Sims_pb2.AddBalloon.SPEECH_TYPE
    message.priority = Sims_pb2.AddBalloon.THOUGHT_PRIORITY if thought else Sims_pb2.AddBalloon.SPEECH_PRIORITY
    message.duration = BUBBLE_DURATION
    icon = UI_pb2.IconInfo()
    icon.icon.type = icon.icon.group = icon.icon.instance = 0
    _put(icon, "name", raw(text))
    _put(message, "category_icon", icon)
    return message


_bubble_owner = _BubbleOwner()
_bubble_alarms = set()   # the game cancels an alarm as soon as nobody holds its handle
_bubbles = {}            # sim id (str) -> the bubble waiting for its confirmation
_bubble_noted = set()
_bubble_misses = [0]     # after two, if our interface file never answered: stop until the next game start
_bubble_movie = [False]  # it answered since the game started, so it is loaded


def _note_once(text):
    """One line per game start in errors.log, so a "no bubbles" report shows where it stopped."""
    if text not in _bubble_noted:
        _bubble_noted.add(text)
        core.log_error(text)


def bubble_ack(sim_id=""):
    """The UI movie confirms that our bubble is on screen (command simulka.bubble_ack)."""
    _bubble_movie[0] = True
    _note_once("bubbles: OK, the game's interface confirmed one")
    pending = _bubbles.get(str(sim_id))
    if pending is not None:
        pending["acked"] = True


def ui_hello(what="", sim_id=""):
    """Our UI movie reports in (command simulka.ui_hello)."""
    if str(what) == "notext":
        _note_once("bubbles: the balloon arrived, but without its text")
        pending = _bubbles.get(str(sim_id))
        if pending is not None:
            pending["again"]()
    else:
        _bubble_movie[0] = True
        _note_once("bubbles: our interface file is loaded")


def _bubble_report():
    """In the background: is our package there, does another mod replace the same file, which game?"""
    try:
        ours, others = core.packages_with_bubble_movie()
        core.log_error("bubbles check: our package: %s; other mods with the same interface file: %s; game version: %s"
                       % (", ".join(ours) or "NOT FOUND", ", ".join(others) or "none", core.game_version() or "?"))
    except Exception as e:
        core.log_error("bubbles check failed: %r" % (e,))


def _start_bubble_report():
    import threading
    thread = threading.Thread(target=_bubble_report, name="simulka-bubble-check")
    thread.daemon = True
    thread.start()


def _real_time_alarm(seconds, callback):
    import alarms
    import clock
    holder = []

    def run(*_):
        _bubble_alarms.difference_update(holder)
        callback()

    handle = alarms.add_alarm_real_time(_bubble_owner, clock.interval_in_real_seconds(seconds), run)
    holder.append(handle)
    _bubble_alarms.add(handle)


def _bubble_text(text):
    text = " ".join(str(text).split())
    return text if len(text) <= BUBBLE_MAX_CHARS else text[:BUBBLE_MAX_CHARS - 1].rstrip() + "\u2026"


def show_bubble(sim_info, text, kind="speech", fallback=None, force=False):
    """Show text in a bubble above the Sim's head; kind "speech" or "thought".
    If no bubble can be shown, fallback() runs instead (if given). Never raises."""
    def fail(why=""):
        if why:
            core.log_error("bubble not shown: %s" % why)
        if fallback is not None:
            try:
                fallback()
            except Exception as e:
                core.log_error("bubble fallback failed: %r" % (e,))
        return False

    try:
        sim = sim_instance(sim_info) if sim_info is not None and text else None
        if sim is None or _try(lambda: sim.is_hidden(), False):
            return fail()                # not on this lot (a phone message): nothing to pin it to
        if _bubble_misses[0] >= 2 and not _bubble_movie[0] and not force:
            return fail()                # without our interface file the game would show an empty balloon
        from distributor.ops import GenericProtocolBufferOp
        from distributor.system import Distributor
        from protocolbuffers.DistributorOps_pb2 import Operation
        thought = kind == "thought"
        color = "" if thought else _try(lambda: mood_color(sim_info), "")
        marker = BUBBLE_MARKER % (("T" if thought else "S#" + color if color else "S") + "@%d" % bubble_seconds())
        message = balloon_message(sim.id, marker + _bubble_text(text), thought)
        sid = str(sim_info.sim_id)
        pending = {"acked": False, "retried": False}

        def send():
            Distributor.instance().add_op(sim, GenericProtocolBufferOp(Operation.ADD_BALLOON, message))

        def again():
            """Once more, one time only, if our movie is there but this bubble got lost. True if sent."""
            if pending["retried"] or not _bubble_movie[0]:
                return False
            pending["retried"] = True
            try:
                send()
                return True
            except Exception as e:
                core.log_error("bubble not sent again: %r" % (e,))
                return False

        pending["again"] = again
        _bubbles[sid] = pending
        send()
    except Exception as e:
        _bubbles.pop(str(_try(lambda: sim_info.sim_id, "")), None)
        return fail("sending failed: %r" % (e,))

    def check():
        if _bubbles.get(sid) is not pending:
            return                        # replaced by a newer bubble on this Sim, which has its own check
        if not pending["acked"] and again():
            return wait()
        del _bubbles[sid]
        if pending["acked"]:
            return
        _bubble_misses[0] += 1
        first = "bubbles: sent, but the game's interface didn't confirm"
        if first not in _bubble_noted:
            _note_once(first)
            _start_bubble_report()
        fail()

    def wait():
        try:
            _real_time_alarm(BUBBLE_ACK_WAIT_SECONDS, check)
        except Exception as e:
            core.log_error("bubble timer failed: %r" % (e,))

    wait()
    return True


def show_ok(title, text, sim_info=None, ok="OK"):
    try:
        from ui.ui_dialog import UiDialogOk
        dialog = UiDialogOk.TunableFactory().default(
            sim_info or active_sim_info(), text=_factory(text), title=_factory(title), text_ok=_factory(ok))
        _show(dialog, sim_info)
    except Exception as e:
        core.log_error("ok dialog failed: %r" % (e,))
        notify(title, text, sim_info)


def show_ok_cancel(title, text, ok, cancel, on_ok, on_cancel=None, sim_info=None):
    """Two buttons; on_ok() / on_cancel() run when the player picks one."""
    try:
        from ui.ui_dialog import UiDialogOkCancel
        dialog = UiDialogOkCancel.TunableFactory().default(
            sim_info or active_sim_info(), text=_factory(text), title=_factory(title),
            text_ok=_factory(ok), text_cancel=_factory(cancel))

        def listener(d):
            try:
                if d.accepted:
                    on_ok()
                elif on_cancel is not None:
                    on_cancel()
            except Exception as e:
                core.log_error("ok/cancel handler failed: %r" % (e,))

        dialog.add_listener(listener)
        _show(dialog, sim_info)
    except Exception as e:
        core.log_error("ok/cancel dialog failed: %r" % (e,))
        notify(title, text, sim_info)


def show_choices(title, text, options, cancel="Cancel", sim_info=None, on_cancel=None):
    """A list of buttons. options: [(label, callback), ...]; the last button is cancel."""
    try:
        from ui.ui_dialog import UiDialog, UiDialogResponse, UiDialogOption
        dialog = UiDialog.TunableFactory().default(
            sim_info or active_sim_info(), text=_factory(text), title=_factory(title),
            dialog_options=UiDialogOption.DISABLE_CLOSE_BUTTON)
        callbacks = {}
        responses = []
        for i, (label, callback) in enumerate(list(options) + [(cancel, on_cancel)]):
            rid = BUTTON_ID + i  # well away from the game's own button ids
            callbacks[rid] = callback
            responses.append(UiDialogResponse(
                sort_order=i, dialog_response_id=rid, text=_factory(label),
                ui_request=UiDialogResponse.UiDialogUiRequest.NO_REQUEST))
        dialog.set_responses(responses)

        def listener(d):
            callback = callbacks.get(d.response)
            if callback is not None:
                try:
                    callback()
                except Exception as e:
                    core.log_error("choice handler failed: %r" % (e,))

        dialog.add_listener(listener)
        _show(dialog, sim_info)
    except Exception as e:
        core.log_error("choice dialog failed: %r" % (e,))
        from simulka.texts import t
        notify(title, t("err_menu"))


def pick_sim(actor_info, title, text, sims, on_pick, cancel="Cancel"):
    """The game's own window with Sims' portraits. on_pick(sim_info) runs for the one chosen."""
    try:
        from ui.ui_dialog_picker import UiSimPicker, SimPickerRow
        dialog = UiSimPicker.TunableFactory().default(actor_info, text=_factory(text), title=_factory(title))
        for si in sims:
            dialog.add_row(SimPickerRow(si.sim_id, tag=si))

        def listener(d):
            try:
                picked = d.get_result_tags() if d.accepted else ()
                if picked:
                    on_pick(picked[0])
            except Exception as e:
                core.log_error("contact handler failed: %r" % (e,))

        dialog.add_listener(listener)
        dialog.show_dialog()
    except Exception as e:
        core.log_error("contact window failed, using buttons: %r" % (e,))
        show_choices(title, text, [(full_name(si), (lambda s=si: on_pick(s))) for si in sims[:MAX_CONNECTIONS]],
                     cancel=cancel, sim_info=actor_info)


_text_dialog_class = []


def _text_input_dialog_class():
    """A text box dialog that doesn't need game tuning files.
    Same approach as the Sims 4 Community Library (CC BY 4.0, ColonolNutty)."""
    if _text_dialog_class:
        return _text_dialog_class[0]
    from ui.ui_dialog_generic import UiDialogTextInputOkCancel

    class SimulkaTextInputDialog(UiDialogTextInputOkCancel):
        INPUT_NAME = "simulka_text"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.text_input_responses = {}
            self.simulka_initial = ""
            self.simulka_max_length = 400
            self.simulka_height = -1

        def on_text_input(self, text_input_name="", text_input=""):
            self.text_input_responses[text_input_name] = text_input
            return False

        def build_msg(self, text_input_overrides=None, additional_tokens=(), **kwargs):
            msg = super().build_msg(additional_tokens=(), **kwargs)
            field = msg.text_input.add()
            field.text_input_name = self.INPUT_NAME
            try:
                field.max_length = self.simulka_max_length
                field.min_length = 0
                field.check_profanity = False
                field.height = self.simulka_height
            except Exception:
                pass
            if self.simulka_initial:
                try:
                    field.initial_value = self._build_localized_string_msg(_factory(self.simulka_initial))
                except Exception:
                    pass
            return msg

    _text_dialog_class.append(SimulkaTextInputDialog)
    return SimulkaTextInputDialog


def ask_text(title, text, on_submit, ok="OK", cancel="Cancel", initial="", sim_info=None, max_length=400,
             height=-1, owner=None):
    """Shows a text box. on_submit(text) runs if the player typed something and clicked OK.
    height: extra pixels on top of one line (the game's own text box setting); -1 = one line."""
    try:
        cls = _text_input_dialog_class()
        dialog = cls.TunableFactory().default(
            owner or sim_info or active_sim_info(), text=_factory(text), title=_factory(title),
            text_ok=_factory(ok), text_cancel=_factory(cancel))
        dialog.simulka_initial = initial
        dialog.simulka_max_length = max_length
        dialog.simulka_height = height

        def listener(d):
            try:
                value = str(d.text_input_responses.get(cls.INPUT_NAME) or "").strip()
                if d.accepted and value:
                    on_submit(value)
            except Exception as e:
                core.log_error("text input handler failed: %r" % (e,))

        dialog.add_listener(listener)
        _show(dialog, sim_info)
        return True
    except Exception as e:
        core.log_error("text input dialog failed: %r" % (e,))
        from simulka.texts import t
        notify(title, t("err_textbox"))
        return False


# --------------------------------------------------------------------------
# Polling the background worker's answers
# --------------------------------------------------------------------------

class _AlarmOwner(object):
    pass


_owner = _AlarmOwner()
_alarm = [None]
_last_tick = [0.0]
_sims_noted = []


def _sims_loaded():
    """False while the game is between two saves or lots: then nobody can tell whom an answer is for.
    True if the game can't list its Sims: answers must not wait forever for that."""
    import services
    manager = _try(lambda: services.sim_info_manager())
    if manager is None:
        return False
    try:
        return any(True for _ in manager.get_all())
    except Exception as e:
        if not _sims_noted:
            _sims_noted.append(True)
            core.log_error("can't list the Sims, so answers are shown without waiting for them: %r" % (e,))
        return True


def _tick(*_):
    _last_tick[0] = time.time()
    if not _sims_loaded():
        return
    try:
        worker.poll()
    except Exception as e:
        core.log_error("poll failed: %r" % (e,))
    if not worker.has_pending() and _alarm[0] is not None:
        _cancel_alarm()


def _cancel_alarm():
    import alarms
    _try(lambda: alarms.cancel_alarm(_alarm[0]))
    _alarm[0] = None


def ensure_polling():
    """Start the timer that checks for answers, if it isn't running."""
    import alarms
    import clock
    if _alarm[0] is not None and time.time() - _last_tick[0] < 5:
        return
    if _alarm[0] is not None:
        _cancel_alarm()
    _last_tick[0] = time.time()
    try:
        _alarm[0] = alarms.add_alarm_real_time(_owner, clock.interval_in_real_seconds(0.5),
                                               _tick, repeating=True)
    except Exception as e:
        core.log_error("real-time alarm unavailable (%r); using game-time alarm" % (e,))
        _alarm[0] = alarms.add_alarm(_owner, clock.interval_in_sim_minutes(1), _tick, repeating=True)


def resume_polling():
    """SIM-049: after each loading screen. The timer may have stopped with the old lot, however fresh its
    last tick is, so it's replaced if an answer is still to come or to be shown."""
    if _alarm[0] is not None:
        _cancel_alarm()
    if worker.has_pending():
        ensure_polling()


_thought_alarm = [None]
THOUGHT_CHECK_SIM_MINUTES = 30   # game time: stops while the game is paused or in Build mode


def start_thought_timer(on_tick):
    """SIM-019: call on_tick() now and then while the game runs. Started again after each load."""
    import alarms
    import clock
    if _thought_alarm[0] is not None:
        _try(lambda: alarms.cancel_alarm(_thought_alarm[0]))
        _thought_alarm[0] = None

    def tick(*_):
        try:
            on_tick()
        except Exception as e:
            core.log_error("thought timer failed: %r" % (e,))

    _thought_alarm[0] = alarms.add_alarm(_owner, clock.interval_in_sim_minutes(THOUGHT_CHECK_SIM_MINUTES),
                                         tick, repeating=True)


def run_in_background(job, on_done):
    worker.submit(job, on_done)
    ensure_polling()
