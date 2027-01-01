"""Stand-ins for the Sims 4 modules Simulka uses, modelled on the game's
decompiled source (ui/ui_dialog.py, ui/ui_dialog_generic.py,
objects/script_object.py, sims/sim.py, sims4/utils.py).

Importing this module installs them into sys.modules. Tests then "play":
open a Sim's menu, pick options, type into text boxes, press buttons.
"""
import enum
import functools
import sys
import collections
import struct
import types
import weakref
import xml.etree.ElementTree as ElementTree
import zlib

COMMANDS = {}
SHOWN = []      # every dialog/notification shown, in order
OUTPUT = []     # cheat console lines
BALLOONS = []   # (first name, AddBalloon message) as the mod sends them
ALARMS = []
ZONE = [0]      # goes up with every loading screen


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    parent, _, child = name.rpartition(".")
    if parent and parent in sys.modules:
        setattr(sys.modules[parent], child, m)
    return m


# ---------------------------------------------------------------- sims4
class flexmethod:  # copied semantics of sims4.utils.flexmethod
    __slots__ = ("__wrapped_method__",)

    def __init__(self, method):
        self.__wrapped_method__ = method

    def __get__(self, instance, owner):
        return functools.partial(self.__wrapped_method__, owner, instance)


class classproperty:
    __slots__ = ("fget",)

    def __init__(self, fget):
        self.fget = fget

    def __get__(self, instance, owner):
        return self.fget(owner)


class CommandType(enum.Enum):
    Live = 1


def Command(name, command_type=None):
    def deco(fn):
        COMMANDS[name] = fn
        return fn
    return deco


class RawText(str):
    pass


class LocalizedText(str):
    """A string the game would build from pieces and fill in itself (names in the game's language)."""


def _comma_list(*items):
    # the game's own wording: "A and B", "A, B and C"
    items = [str(i) for i in items]
    return LocalizedText(items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1])


def _new_lines(*items):
    for i in items:
        assert isinstance(i, (RawText, LocalizedText)), "the game only joins localized strings: %r" % (i,)
    return LocalizedText("\n".join(items))


_mod("sims4")
_mod("sims4.commands", Command=Command, CommandType=CommandType, CheatOutput=lambda conn: OUTPUT.append)
_mod("sims4.utils", flexmethod=flexmethod, classproperty=classproperty)
_mod("sims4.localization", LocalizationHelperTuning=types.SimpleNamespace(
    get_raw_text=RawText, get_comma_separated_list=_comma_list, get_new_line_separated_strings=_new_lines,
    get_name_value_pair=lambda name, value, comma_override=False: LocalizedText("%s: %s" % (name, value))))


# ---------------------------------------------------------------- packages in the Mods folder
# The game reads a menu category twice: its Python from the tuning (sims4/tuning/instance_manager.py),
# its interface from the SimData, with the name from the string table of the game's language.
PIE_MENU_CATEGORY = 65657188    # sims4/resources.py
CATEGORIES = {}     # id -> class, what Python knows
CATEGORY_DATA = {}  # id -> {column: value}, what the interface knows
STRINGS = {}        # (locale, key) -> text
LOCALE = [0]        # the language the game runs in (0 = English, 0x12 = Russian)
FLAT_CLICKS = [False]   # True only on the code before SIM-057 (verify.sh): click("Group > x") finds "Group: x"


def package_resources(data):
    """{(type, group, instance): bytes} of a .package."""
    assert data[:8] == b"DBPF\x02\0\0\0", "not a package"
    count, size, pos = (struct.unpack_from("<I", data, o)[0] for o in (36, 44, 64))
    assert size == 4 + 32 * count and data[pos:pos + 4] == bytes(4), "the game doesn't start"
    # every other header field is 0 in packages the game loads, except 3 at byte 60
    fields = {o: struct.unpack_from("<I", data, o)[0] for o in range(8, 96, 4)}
    assert fields.pop(8) == 1 and fields.pop(60) == 3, "unknown package version"
    assert not any(v for o, v in fields.items() if o not in (36, 44, 64)), "unknown header field"
    assert pos + size == len(data), "the index isn't at the end"
    out, end = {}, 96
    for n in range(count):
        t, g, hi, lo, at, packed, full, how, committed = struct.unpack_from("<7IHH", data, pos + 4 + 32 * n)
        assert (how, committed, packed >> 31, at) == (0x5A42, 1, 1, end)
        end = at + (packed & 0x7FFFFFFF)
        assert end <= pos
        body = zlib.decompress(data[at:end])
        assert len(body) == full and (t, g, hi << 32 | lo) not in out
        out[t, g, hi << 32 | lo] = body
    return out


def read_simdata(data):
    """(name, schema name, schema hash, {column: value}) of a SimData with one row."""
    def i32(at):
        return struct.unpack_from("<i", data, at)[0]

    def text(at):
        at += i32(at)
        return data[at:data.index(b"\0", at)].decode("ascii")

    assert data[:8] == b"DATA\x01\x01\0\0"
    table, schema = 8 + i32(8), 16 + i32(16)
    assert (i32(12), i32(20), i32(table + 24)) == (1, 1, 1) and table + 8 + i32(table + 8) == schema
    row, columns, values = table + 20 + i32(table + 20), schema + 16 + i32(schema + 16), {}
    assert row % 16 == 0 and schema % 16 == 0 and i32(table + 16) == i32(schema + 12)
    align = {0: 1, 6: 4, 8: 8, 14: 4, 18: 8, 19: 8, 20: 4}
    layouts = {0: "<?", 6: "<i", 8: "<q", 14: "<iI", 18: "<Q", 19: "<QII", 20: "<I"}
    hashes = []
    for n in range(i32(schema + 20)):
        at = columns + 20 * n
        name_hash, kind, _, offset = struct.unpack_from("<IHHI", data, at + 4)
        hashes.append(name_hash)
        assert offset % align[kind] == 0 and offset < i32(schema + 12)
        value = struct.unpack_from(layouts[kind], data, row + offset)
        values[text(at)] = value[0] if len(value) == 1 else value
    assert hashes == sorted(hashes), "the game looks columns up by their hash"
    return text(table), text(schema), struct.unpack_from("<I", data, schema + 8)[0], values


def read_strings(data):
    """{key: text} of a string table."""
    assert data[:7] == b"STBL\x05\0\0"
    out, at = {}, 21
    for _ in range(struct.unpack_from("<Q", data, 7)[0]):
        key, _, size = struct.unpack_from("<IBH", data, at)
        out[key] = data[at + 7:at + 7 + size].decode("utf-8")
        at += 7 + size
    assert at == len(data)
    assert struct.unpack_from("<I", data, 17)[0] == sum(len(t.encode("utf-8")) + 1 for t in out.values())
    return out


def start_game(*packages, **kwargs):
    """The game starts with these packages in Mods. locale=: the language it runs in."""
    CATEGORIES.clear()
    CATEGORY_DATA.clear()
    STRINGS.clear()
    LOCALE[0] = kwargs.get("locale", 0)
    for package in packages:
        for (kind, group, instance), data in package_resources(package).items():
            if kind == PIE_MENU_CATEGORY:
                root = ElementTree.fromstring(data)
                assert (root.get("c"), root.get("m")) == ("PieMenuCategory", "interactions.pie_menu_category")
                CATEGORIES[instance] = type(root.get("n"), (), {"guid64": instance, "_parent": None})
            elif kind == 0x545AC67A and group == 0x00E9D967:
                CATEGORY_DATA[instance] = read_simdata(data)[3]
            elif kind == 0x220557DA:
                STRINGS.update({(instance >> 56, key): text for key, text in read_strings(data).items()})


_mod("sims4.resources", Types=types.SimpleNamespace(PIE_MENU_CATEGORY=PIE_MENU_CATEGORY))
_MANAGERS = {PIE_MENU_CATEGORY: types.SimpleNamespace(get=lambda key: CATEGORIES.get(key))}


# ---------------------------------------------------------------- ui
class ButtonType:
    DIALOG_RESPONSE_CLOSED = -1
    DIALOG_RESPONSE_OK = 10001
    DIALOG_RESPONSE_CANCEL = 10002


class UiDialogOption(enum.IntFlag):
    DISABLE_CLOSE_BUTTON = 1


class UiDialogResponse:
    class UiDialogUiRequest(enum.Enum):
        NO_REQUEST = 0

    # the arguments of the game's own (ui/ui_dialog.py); any other name is a TypeError there too
    def __init__(self, sort_order=0, dialog_response_id=10000, text=None, subtext=None,
                 ui_request=UiDialogUiRequest.NO_REQUEST, response_command=None, disabled_text=None,
                 audio_event_name=None, tutorial_id=None, tooltip_text=None, button_icon=None,
                 loots_for_response=None, ui_message_name=None, ui_message_tuned_args=None, build_buy_filters=None):
        self.sort_order, self.dialog_response_id, self.text = sort_order, dialog_response_id, text
        self.ui_request = ui_request


class _Factory:
    def __init__(self, cls):
        self.cls = cls

    def default(self, owner, **kwargs):
        return self.cls(owner, **kwargs)


class UiDialog:
    def __init__(self, owner, resolver=None, target_sim_id=None, **kwargs):
        self._owner = owner.ref() if owner is not None else None   # the game keeps it weakly
        self.response = None
        self.zone = None    # the loading screen after which it was registered for answers
        self._listeners = []
        self._additional_responses = ()
        self.icon = None
        for k, v in kwargs.items():
            setattr(self, k, v)

    @classmethod
    def TunableFactory(cls):
        return _Factory(cls)

    @property
    def owner(self):
        return self._owner() if self._owner is not None else None

    @property
    def accepted(self):
        return self.response is not None and self.response != ButtonType.DIALOG_RESPONSE_CLOSED

    def has_responses(self):
        return bool(self._additional_responses)

    def set_responses(self, responses):
        self._additional_responses = tuple(responses)

    def add_listener(self, cb):
        self._listeners.append(cb)

    def show_dialog(self, icon_override=None, **kwargs):
        self.icon = icon_override
        self.build_msg()
        self._shown()

    def _shown(self):
        # dialog_show in ui/ui_dialog_service.py: only a window with buttons can be answered
        if self.has_responses():
            self.zone = ZONE[0]
        SHOWN.append(self)

    def build_msg(self, additional_tokens=(), **kwargs):
        for factory in [getattr(self, "title", None), self.text] + [r.text for r in self._additional_responses]:
            if factory is not None:
                assert isinstance(factory(), (RawText, LocalizedText)), "the game's messages take localized strings"
        for r in self._additional_responses:   # what a protobuf field accepts
            assert type(r.dialog_response_id) is int and isinstance(r.ui_request, UiDialogResponse.UiDialogUiRequest)
        return types.SimpleNamespace(text_input=_RepeatedField())

    def respond(self, response):
        # like dialog_respond in ui/ui_dialog_service.py: a window closes with its first answer, and
        # each loading screen brings a new service that doesn't know the older windows
        if self.response is not None or self.zone != ZONE[0]:
            return False
        self.response = response
        for cb in list(self._listeners):
            cb(self)
        return True

    # helpers for tests
    def title_text(self):
        return self.title() if callable(getattr(self, "title", None)) else ""

    def body_text(self):
        return self.text() if callable(getattr(self, "text", None)) else ""

    def button_labels(self):
        return [r.text() for r in self._additional_responses]

    def press(self, label):
        for r in self._additional_responses:
            if r.text() == label:
                return self.respond(r.dialog_response_id)
        raise AssertionError("no button %r in %r" % (label, self.button_labels()))


class UiDialogOk(UiDialog):
    def has_responses(self):
        return True     # OK

    @property
    def accepted(self):
        return self.response == ButtonType.DIALOG_RESPONSE_OK

    def ok(self):
        return self.respond(ButtonType.DIALOG_RESPONSE_OK)


class UiDialogOkCancel(UiDialogOk):
    def cancel(self):
        return self.respond(ButtonType.DIALOG_RESPONSE_CANCEL)


class _RepeatedField(list):
    def add(self):
        item = types.SimpleNamespace()
        self.append(item)
        return item


class UiDialogTextInput(UiDialog):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.text_inputs = ()
        self.text_input_responses = {}
        self.last_msg = None

    def on_text_input(self, text_input_name="", text_input=""):
        return False

    def _build_localized_string_msg(self, factory, *tokens):
        return factory()

    def show_dialog(self, icon_override=None, **kwargs):
        self.icon = icon_override
        self.last_msg = self.build_msg()
        self._shown()

    def type_and_ok(self, text):
        for field in self.last_msg.text_input:
            self.on_text_input(field.text_input_name, text)
        return self.ok()


class UiDialogTextInputOkCancel(UiDialogOkCancel, UiDialogTextInput):
    pass


class UiDialogNotification(UiDialog):
    # same values as the game's ui/ui_dialog_notification.py
    class UiDialogNotificationLevel(enum.IntEnum):
        PLAYER = 0
        SIM = 1

    class UiDialogNotificationVisualType(enum.IntEnum):
        INFORMATION = 0
        SPEECH = 1
        SPECIAL_MOMENT = 2

    class UiDialogNotificationExpandBehavior(enum.IntEnum):
        USER_SETTING = 0
        FORCE_EXPAND = 1

    expand_behavior = UiDialogNotificationExpandBehavior.USER_SETTING
    visual_type = UiDialogNotificationVisualType.INFORMATION
    information_level = UiDialogNotificationLevel.SIM
    sent_to = None      # the Sim the message was sent through, None: sent without one

    def build_msg(self, additional_tokens=(), **kwargs):
        # build_icon_info_msg in distributor/shared_messages.py reads the portrait's (id, manager id)
        if self.icon is not None:
            self.icon[1].icon_info
        return super().build_msg(additional_tokens, **kwargs)

    def _shown(self):
        # distribute_dialog in ui/ui_dialog_notification.py
        owner = self.owner
        self.sent_to = owner if owner is not None and owner.valid_for_distribution else None
        super()._shown()


class SimPickerRow:
    def __init__(self, sim_id=None, tag=None):
        self.sim_id, self.tag, self.option_id = sim_id, tag, None


class UiSimPicker(UiDialogOkCancel):   # like ui/ui_dialog_picker.py
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.picker_rows, self.picked_results = [], []

    def add_row(self, row):
        assert isinstance(row, SimPickerRow)
        row.option_id = len(self.picker_rows)
        self.picker_rows.append(row)

    def get_result_tags(self):
        return [r.tag for r in self.picker_rows if r.option_id in self.picked_results]

    # helpers for tests
    def names(self):
        return [r.tag.first_name for r in self.picker_rows]

    def pick(self, sim_info):
        self.picked_results = [r.option_id for r in self.picker_rows if r.tag is sim_info]
        assert self.picked_results
        return self.ok()


_mod("ui")
_mod("ui.ui_dialog", UiDialog=UiDialog, UiDialogOk=UiDialogOk, UiDialogOkCancel=UiDialogOkCancel,
     UiDialogResponse=UiDialogResponse, UiDialogOption=UiDialogOption, ButtonType=ButtonType)
_mod("ui.ui_dialog_generic", UiDialogTextInputOkCancel=UiDialogTextInputOkCancel)
_mod("ui.ui_dialog_notification", UiDialogNotification=UiDialogNotification)
_mod("ui.ui_dialog_picker", UiSimPicker=UiSimPicker, SimPickerRow=SimPickerRow)
_mod("distributor")
_mod("distributor.shared_messages", IconInfoData=lambda obj_instance=None: ("icon", obj_instance))


# Messages to the game's interface. Only the fields the game's .proto files have can be set.
class ResourceKey:
    __slots__ = ("type", "group", "instance")


class ManagerObjectId:
    __slots__ = ("object_id", "manager_id")


class IconInfo:
    __slots__ = ("name", "icon", "desc", "icon_object", "tooltip")

    def __init__(self):
        self.icon = ResourceKey()


class AddBalloonMessage:
    __slots__ = ("sim_id", "icon", "icon_sim_id", "overlay", "type", "priority", "duration",
                 "icon_object", "category_icon", "view_offset_override", "rel_track")
    THOUGHT_TYPE, SPEECH_TYPE = 0, 1
    SPEECH_PRIORITY, THOUGHT_PRIORITY = 1, 2

    def __init__(self):
        self.icon_object = ManagerObjectId()


class GenericProtocolBufferOp:
    def __init__(self, type_constant, protocol_buffer, block_on_task_owner=True):
        self.type_constant, self.protocol_buffer = type_constant, protocol_buffer


class Distributor:
    @classmethod
    def instance(cls):
        return cls()

    def add_op(self, obj, op):
        assert op.type_constant == "ADD_BALLOON" and op.protocol_buffer.sim_id == obj.id
        BALLOONS.append((obj.sim_info.first_name, op.protocol_buffer))


class NewerAddBalloon:
    """The game's own balloon class wants more with each update; the mod must not use it."""
    def __init__(self, balloon_request, sim):
        balloon_request.field_of_the_next_update


_mod("distributor.ops", GenericProtocolBufferOp=GenericProtocolBufferOp)
_mod("distributor.system", Distributor=Distributor)
_mod("balloon")
_mod("balloon.balloon_ops", AddBalloon=NewerAddBalloon)
_mod("protocolbuffers")
_mod("protocolbuffers.Sims_pb2", AddBalloon=AddBalloonMessage)
_mod("protocolbuffers.UI_pb2", IconInfo=IconInfo)
_mod("protocolbuffers.DistributorOps_pb2", Operation=types.SimpleNamespace(ADD_BALLOON="ADD_BALLOON"))


# ---------------------------------------------------------------- timers
# Like the game's alarms.py: the owner must allow weak references, and an alarm whose handle
# nobody keeps is cancelled at once (build 15's bubbles broke on both).
class _Alarm:
    def __init__(self, cb, repeating=False):
        self.cb, self.active, self.repeating = cb, True, repeating


class _AlarmHandle:
    def __init__(self, alarm, owner):
        self.alarm = alarm
        self.owner = weakref.ref(owner)
        weakref.finalize(self, setattr, alarm, "active", False)


def _add_alarm(owner, span, cb, repeating=False):
    a = _Alarm(cb, repeating)
    handle = _AlarmHandle(a, owner)
    ALARMS.append(a)
    return handle


def _cancel_alarm(handle):
    handle.alarm.active = False


_mod("alarms", add_alarm_real_time=_add_alarm, add_alarm=_add_alarm, cancel_alarm=_cancel_alarm)
_mod("clock", interval_in_real_seconds=lambda s: s, interval_in_sim_minutes=lambda m: m)


# ---------------------------------------------------------------- interactions
class TestResult:
    def __init__(self, result, reason=""):
        self.result, self.reason = result, reason

    def __bool__(self):
        return self.result


TestResult.TRUE = TestResult(True)


class InteractionSource(enum.Enum):
    PIE_MENU = 0
    AUTONOMY = 1
    SCRIPT = 2


class InteractionContext:
    SOURCE_PIE_MENU = InteractionSource.PIE_MENU
    SOURCE_AUTONOMY = InteractionSource.AUTONOMY
    SOURCE_SCRIPT = InteractionSource.SCRIPT

    def __init__(self, sim, source):
        self.sim, self.source = sim, source


class SuperInteraction:
    INSTANCE_SUBCLASSES_ONLY = True
    category = None

    def __init__(self, sim, target):
        self.sim, self.target = sim, target

    @classmethod
    def potential_interactions(cls, target, context, **kwargs):
        yield AffordanceObjectPair(cls, target)

    @classmethod
    def get_pie_menu_category(cls, **kwargs):
        return cls.category


AffordanceObjectPair = collections.namedtuple("AffordanceObjectPair", ("affordance", "target"))


def phone_app(name, guid, parent=None):
    return type(name, (), {"guid64": guid, "_parent": parent})


def phone_option(name, category):
    return type(name, (SuperInteraction,), {"category": category, "get_name": classmethod(lambda cls: cls.__name__),
                                            "phone_notification_tests": None})


APP_TRAVEL, APP_SOCIAL = phone_app("phone_Travel", 101), phone_app("phone_Social", 102)
FOLDER = phone_app("phone_Social_Folder", 103, parent=APP_SOCIAL)
PHONE_APPS = {a.guid64: a for a in (APP_TRAVEL, APP_SOCIAL, FOLDER)}   # what the interface knows


_mod("event_testing")
_mod("event_testing.results", TestResult=TestResult)
_mod("interactions")
_mod("interactions.base")
_mod("interactions.base.super_interaction", SuperInteraction=SuperInteraction)
_mod("interactions.context", InteractionContext=InteractionContext)


class VanillaSocial:
    pass


class ScriptObject:
    _super_affordances = (VanillaSocial,)

    @flexmethod
    def super_affordances(cls, inst, context=None):  # like objects/script_object.py
        inst_or_cls = inst if inst is not None else cls
        for sa in inst_or_cls._super_affordances:
            yield sa


class ClientObjectMixin:
    pass


class GameObject(ClientObjectMixin, ScriptObject):
    is_sim = False


class Sim(GameObject):  # like sims/sim.py
    is_sim = True

    def __init__(self, sim_info):
        self.sim_info = sim_info

    @property
    def id(self):
        return self.sim_info.sim_id

    hidden_flags = 0
    icon_info = (0, 0)

    def is_hidden(self, allow_hidden_flags=0):
        return bool(self.hidden_flags & ~allow_hidden_flags)

    _phone_affordances = [phone_option("phone_Travel", APP_TRAVEL), phone_option("phone_TravelWith", APP_TRAVEL),
                          phone_option("phone_TravelHome", APP_TRAVEL), phone_option("phone_Loose", None),
                          phone_option("phone_TextJoke", FOLDER), phone_option("phone_TextFlirt", FOLDER),
                          phone_option("phone_TextMean", FOLDER), phone_option("phone_Chat", APP_SOCIAL),
                          phone_option("phone_InviteOver", APP_SOCIAL)]

    def potential_phone_interactions(self, context, **kwargs):
        for affordance in self._phone_affordances:
            for aop in affordance.potential_interactions(self, context, **kwargs):
                yield aop

    @flexmethod
    def super_affordances(cls, inst, context=None):
        inst_or_cls = inst if inst is not None else cls
        for affordance in super(GameObject, inst_or_cls).super_affordances(context):
            yield affordance


class Zone:
    def on_loading_screen_animation_finished(self):
        return "zone ready"


_mod("objects")
_mod("objects.game_object", GameObject=GameObject)
_mod("zone", Zone=Zone)
_mod("sims")
_mod("sims.sim", Sim=Sim)


# ---------------------------------------------------------------- Sims
# the names the game shows the player (its own text, not the internal trait name)
TRAIT_DISPLAY = {"trait_Goofball": "Goofball", "trait_Snob": "Snob", "trait_HotHeaded": "Hot-Headed",
                 "trait_Romantic": "Romantic"}


def trait(name):
    return type(name, (), {"trait_type": "TraitType.PERSONALITY",
                           "display_name": staticmethod(lambda sim_info: LocalizedText(TRAIT_DISPLAY[name]))})


Mood_Playful = type("Mood_Playful", (), {})
career_Adult_Painter = type("career_Adult_Painter", (), {"user_level": 4})


GAME = [0]   # which game is loaded: Sims get different ids in different games (not in Save As copies)


class FakeSimInfo:
    def __init__(self, sid, first, last, traits, household_id=10, human=True):
        self._sid, self.first_name, self.last_name = sid, first, last
        self.household_id = household_id
        self.is_human = human
        self.age = types.SimpleNamespace(name="YOUNGADULT")
        self.gender = types.SimpleNamespace(name="FEMALE")
        self.species = types.SimpleNamespace(name="HUMAN" if human else "DOG")
        self.trait_tracker = types.SimpleNamespace(personality_traits=[trait(t) for t in traits])
        self.career_tracker = types.SimpleNamespace(careers={1: career_Adult_Painter()})
        self.primary_aspiration = type("Aspiration_PaintingProdigy", (), {})
        self.household = types.SimpleNamespace(name=last)
        self.Buffs = []
        self.sim = Sim(self)

    @property
    def sim_id(self):
        return self._sid + 1000 * GAME[0]

    @property
    def id(self):
        return self.sim_id

    # sims/sim_info_base_wrapper.py: a Sim removed from the game has no manager any more
    manager = types.SimpleNamespace(id=1)

    @property
    def valid_for_distribution(self):
        return self.manager is not None and self.id is not None

    @property
    def icon_info(self):
        return self.id, self.manager.id

    def ref(self, callback=None):
        return weakref.ref(self, callback)

    def get_sim_instance(self, *, allow_hidden_flags=0):
        # sims/sim_info.py: nothing for a Sim who is hidden (at work, in a rabbit hole)
        sim = self.sim
        return None if sim is None or sim.is_hidden(allow_hidden_flags) else sim

    def get_mood(self):
        return Mood_Playful

    def incest_prevention_test(self, other):
        # like the game: False when the two are family
        bits = RELATIONS.get((self._sid, other._sid), ([], 0))[0]
        return not any(getattr(b, "counts_as_incest", False) for b in bits)


ALEX = FakeSimInfo(1, "Alex", "Rivera", ["trait_Goofball"])
MIA = FakeSimInfo(2, "Mia", "Chen", ["trait_Snob", "trait_HotHeaded"], household_id=20)
BELLA = FakeSimInfo(3, "Bella", "Goth", ["trait_Romantic"], household_id=30)
DOG = FakeSimInfo(4, "Rex", "Rivera", [], human=False)
LIN = FakeSimInfo(5, "Lin", "Chen", ["trait_Romantic"], household_id=40)   # Mia's mother, not on this lot
EVERYONE = [ALEX, MIA, BELLA, DOG, LIN]


def relbit(name, shown_as, family=False, visible=True):
    """A relationship label as the game has it: internal name, its text for the player, family flag."""
    return type(name, (), {"counts_as_incest": family, "visible": visible,
                           "display_name": staticmethod(lambda sim, other, d=shown_as: LocalizedText(d))})


GOOD_FRIENDS = relbit("RelationshipBit_GoodFriends", "Good Friends")
HIDDEN_BIT = relbit("hidden_Thing", "hidden", visible=False)
MOTHER = relbit("family_Mother", "Mother", family=True)
DAUGHTER = relbit("family_Daughter", "Daughter", family=True)
SPOUSE = relbit("romantic-Married", "Spouse")
ENEMY = relbit("friendship-Enemy", "Enemy")
ACQUAINTANCE = relbit("friendship-Acquaintances", "Acquaintances")

# (sim, other) by base id -> (labels, friendship). Pairs not listed: good friends, 42.7, and
# they don't show up among each other's family and close people. Tests fill this in.
RELATIONS = {}


def relate(a, b, bits_ab, score, bits_ba=None):
    RELATIONS[(a._sid, b._sid)] = (bits_ab, score)
    RELATIONS[(b._sid, a._sid)] = (bits_ba if bits_ba is not None else bits_ab, score)


class FakeRelService:
    def get_relationship_score(self, a, b, track):
        return RELATIONS.get((a % 1000, b % 1000), (None, 42.7))[1]

    def get_all_bits(self, a, target_sim_id=None):
        r = RELATIONS.get((a % 1000, target_sim_id % 1000))
        return list(r[0]) if r else [GOOD_FRIENDS, HIDDEN_BIT]

    def get_target_sim_infos(self, sim_id):
        return tuple(s for s in EVERYONE if (sim_id % 1000, s._sid) in RELATIONS)


_mod("relationships")
_mod("relationships.global_relationship_tuning",
     RelationshipGlobalTuning=types.SimpleNamespace(REL_INSPECTOR_TRACK="friendship"))

_now = types.SimpleNamespace(hour=lambda: 18, minute=lambda: 5, day=lambda: 2)
SAVE_SLOT = [7]   # 0 = a new game that hasn't been saved yet
HOUSEHOLD = [10]  # the household the player controls in the loaded game
_mod("services",
     get_instance_manager=_MANAGERS.__getitem__,     # services/__init__.py: a KeyError for an unknown type
     active_sim_info=lambda: ALEX,
     active_household_id=lambda: HOUSEHOLD[0],
     active_household=lambda: types.SimpleNamespace(sim_info_gen=lambda: iter([ALEX, DOG])),
     sim_info_manager=lambda: types.SimpleNamespace(
         get_all=lambda: [ALEX, MIA, BELLA, DOG],
         get=lambda sim_id: next((s for s in (ALEX, MIA, BELLA, DOG, LIN) if s.sim_id == sim_id), None),
         instanced_sims_gen=lambda: iter([ALEX.sim, MIA.sim, DOG.sim])),
     relationship_service=lambda: FakeRelService(),
     time_service=lambda: types.SimpleNamespace(sim_now=_now),
     current_zone_id=lambda: 5,
     get_persistence_service=lambda: types.SimpleNamespace(
         get_zone_proto_buff=lambda z: types.SimpleNamespace(name="Painter's Loft"),
         get_save_slot_proto_buff=lambda: types.SimpleNamespace(slot_id=SAVE_SLOT[0])),
     current_region=lambda: type("Region_WillowCreek", (), {}),
     season_service=lambda: None)



class PersistenceService:
    """Same shape as the game's: save_game_gen is a generator, returns 0 (SUCCESS) when saved.
    Slot 0 is the temporary save the game makes when Sims travel."""
    FAIL = [False]

    def save_game_gen(self, timeline, save_game_data, send_save_message=True, check_cooldown=False):
        yield "saving"
        if PersistenceService.FAIL[0]:
            return 2
        SAVE_SLOT[0] = save_game_data.slot_id
        return 0


SaveGameData = collections.namedtuple("SaveGameData", ("slot_id", "slot_name", "force_override", "auto_save_slot_id"))
_mod("services.persistence_service", PersistenceService=PersistenceService, SaveGameData=SaveGameData)

# ---------------------------------------------------------------- player actions
def pie_menu(actor_info, target_info, source=InteractionSource.PIE_MENU):
    """What the game does when the player clicks target: collect affordances and test them."""
    target = target_info.sim
    context = InteractionContext(actor_info.sim, source)
    shown = []
    for aff in target.super_affordances(context):
        test = getattr(aff, "_test", None)
        if test is None or test(target, context):
            shown.append(aff)
    return shown


def menu(actor_info, target_info, **kw):
    """What the player sees: {group name, or None for the first circle: {option: affordance}}.
    Like the game's interface, it only knows the categories that came in a package, as SimData."""
    shown = {}
    for aff in pie_menu(actor_info, target_info, **kw):
        if not hasattr(aff, "get_name"):
            continue
        # interactions/choices.py _add_menu_item, then server_commands/interaction_commands.py
        category, group = aff.get_pie_menu_category(), None
        name = aff.get_name(target_info.sim, InteractionContext(actor_info.sim, InteractionSource.PIE_MENU))
        if category is not None:
            assert category.guid64 in CATEGORY_DATA, "the menu is broken: unknown category"
            group = STRINGS.get((LOCALE[0], CATEGORY_DATA[category.guid64]["_display_name"]))
            assert group, "the menu is broken: a category without a name"
        options = shown.setdefault(group, {})
        assert name not in options
        options[name] = aff
    return shown


def _menu_paths(actor_info, target_info, **kw):
    return {(group + " > " if group else "") + name: aff
            for group, options in menu(actor_info, target_info, **kw).items() for name, aff in options.items()}


def menu_labels(actor_info, target_info, **kw):
    """The options with the group they are in: "Simulka AI > Talk..."."""
    return list(_menu_paths(actor_info, target_info, **kw))


def click(actor_info, target_info, label):
    paths = _menu_paths(actor_info, target_info)
    aff = paths.get(label) or (paths.get(label.replace(" > ", ": ", 1)) if FLAT_CLICKS[0] else None)
    if aff is None:
        raise AssertionError("no menu option %r in %r" % (label, menu_labels(actor_info, target_info)))
    return aff(actor_info.sim, target_info.sim)._run_interaction_gen(timeline=None)


def phone(actor_info):
    """The player opens the phone: {app: {option: aop}}. Like the game's interface: options without an
    app aren't shown, and one with an app it doesn't know is an error (the phone doesn't open)."""
    context = InteractionContext(actor_info.sim, InteractionSource.PIE_MENU)
    apps = {}
    for aop in actor_info.sim.potential_phone_interactions(context):
        test = getattr(aop.affordance, "_test", None)
        if test is not None and not test(aop.target, context):
            continue
        assert aop.affordance.phone_notification_tests is None
        category = aop.affordance.get_pie_menu_category()
        if category is None:
            continue
        assert category.guid64 in PHONE_APPS, "the phone doesn't open"
        apps.setdefault(category.__name__, {})[aop.affordance.get_name()] = aop
    return apps


def tap(actor_info, app, option):
    aop = phone(actor_info)[app][option]
    return aop.affordance(actor_info.sim, aop.target)._run_interaction_gen(timeline=None)


def run_timers():
    for a in list(ALARMS):
        if a.active:
            a.active = a.repeating
            a.cb(a)


def load_zone(alarms_stop=True):
    """A loading screen. The alarms of the old lot stop with it, though their handles are still there."""
    ZONE[0] += 1
    for a in ALARMS:
        a.active = a.active and not alarms_stop
    return Zone().on_loading_screen_animation_finished()


def save_game(slot, auto_save_slot=None):
    """The player saves (slot = the slot written; 0 = the temporary save made for travel)."""
    gen = PersistenceService().save_game_gen(None, SaveGameData(slot, "My game", True, auto_save_slot))
    try:
        while True:
            next(gen)
    except StopIteration as done:
        return done.value
