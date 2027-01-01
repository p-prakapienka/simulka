"""Tests for the mod's AI, settings and memory code (no game needed).

Run:  python -m unittest discover -s tests -v
"""
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "mod"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
os.environ.setdefault("SIMULKA_MOD_DIR", tempfile.mkdtemp())

import fake_ai  # noqa: E402
from held_files import Held  # noqa: E402
from simulka import ai, core, migrate, settings, worker  # noqa: E402


def chat_request(msg="Hi Mia!", style="talk"):
    return {"style": style, "message": msg, "save_id": "slot1",
            "actor": {"id": "1", "name": "Alex Rivera", "traits": ["Goofball"]},
            "target": {"id": "2", "name": "Mia Chen", "traits": ["Snob"], "mood": "Tense"},
            "context": {"time": "18:30", "relationship": {"friendship": 40, "bits": ["Friends"]}}}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = fake_ai.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        fake_ai.BEHAVIOUR.clear()
        del fake_ai.CALLS[:]
        del fake_ai.AUTH[:]
        del fake_ai.GIGA_LOGINS[:]
        fake_ai.EMPTY.clear()
        fake_ai.GIGA_PASSES.clear()
        fake_ai.RUNNING.update(now=0, most=0)
        ai._logins.clear()
        self.tmp = tempfile.mkdtemp()
        core.set_mod_dir(self.tmp)
        ai.CHAIN.__init__()
        ai.RETRY_DELAYS[:] = [0.0, 0.0]
        ai._alt_model.clear()
        ai._model_list.clear()
        self.write_settings()

    def write_settings(self, **kw):
        with open(settings.path(), "w", encoding="utf-8") as fh:
            fh.write(fake_ai.settings_text(self.port, **kw))

    def provs(self):
        return ai.providers_from_settings(settings.load())


class SettingsTests(Base):
    def test_file_created_with_template(self):
        os.remove(settings.path())
        s = settings.load()
        self.assertEqual(s["gemini_key"], "")
        text = open(settings.path(), encoding="utf-8").read()
        self.assertIn("gemini_key = \n", text)
        self.assertIn("https://aistudio.google.com/apikey", text)

    def test_forgiving_parsing(self):
        parsed = settings.parse('﻿  GEMINI_KEY =  "AIzaABC123456789"  \n# comment = x\n'
                                'groq_key=“gsk_123456789012”\nlanguage = Russian\n')
        self.assertEqual(parsed["gemini_key"], "AIzaABC123456789")
        self.assertEqual(parsed["groq_key"], "gsk_123456789012")
        self.assertEqual(parsed["language"], "Russian")
        self.assertNotIn("# comment", parsed)

    def test_set_value_keeps_other_values(self):
        settings.set_value("language", "Polish")
        s = settings.load()
        self.assertEqual(s["language"], "Polish")
        self.assertEqual(s["groq_key"], "gsk_FAKEKEY_0123456789")

    def test_only_configured_providers_used(self):
        self.write_settings(gemini="", groq="PASTE", ollama="no")
        self.assertEqual(self.provs(), [])
        self.write_settings(gemini="", ollama="yes")
        self.assertEqual([p["name"] for p in self.provs()], ["Groq", "Ollama"])


class SettingsFileTests(Base):
    """SIM-046: changing a setting must never erase the keys."""
    TEXT = ("# \u041c\u043e\u0438 \u043a\u043b\u044e\u0447\u0438\r\ngemini_key = AIzaMINE_0123456789\r\n"
            "language = \u0420\u0443\u0441\u0441\u043a\u0438\u0439\r\nmy_extra = 5\r\n")

    def setUp(self):
        super(SettingsFileTests, self).setUp()
        core._waited[:] = [0.0, 0.0]

    def put(self, raw):
        with open(settings.path(), "wb") as fh:
            fh.write(raw)

    def raw(self):
        with open(settings.path(), "rb") as fh:
            return fh.read()

    def log(self):
        try:
            with open(os.path.join(core.data_dir(), "errors.log"), encoding="utf-8") as fh:
                return fh.read()
        except FileNotFoundError:
            return ""

    def test_every_way_notepad_saves(self):
        for raw in (self.TEXT.encode("utf-8"), self.TEXT.encode("utf-8-sig"), self.TEXT.encode("cp1251"),
                    b"\xff\xfe" + self.TEXT.encode("utf-16-le"), b"\xfe\xff" + self.TEXT.encode("utf-16-be")):
            with self.subTest(start=raw[:4]):
                self.put(raw)
                self.assertEqual(settings.load()["language"], "\u0420\u0443\u0441\u0441\u043a\u0438\u0439")
                self.assertTrue(settings.set_value("thoughts", "off"))
                self.raw().decode("utf-8")
                s = settings.load()
                self.assertEqual([s[k] for k in ("gemini_key", "language", "thoughts", "my_extra")],
                                 ["AIzaMINE_0123456789", "\u0420\u0443\u0441\u0441\u043a\u0438\u0439", "off", "5"])

    def test_missing_codecs_dont_cost_the_keys(self):
        class Raw(bytes):
            def decode(self, codec="utf-8", errors="strict"):
                if codec != "utf-8":
                    raise LookupError("unknown encoding: " + codec)
                return bytes.decode(self, codec, errors)

            def replace(self, *args):
                return Raw(bytes.replace(self, *args))

            def __getitem__(self, i):
                got = bytes.__getitem__(self, i)
                return Raw(got) if isinstance(i, slice) else got
        ansi = settings.parse(settings._decode(Raw(self.TEXT.encode("cp1251"))))
        self.assertEqual(ansi["language"], "\u0420\u0443\u0441\u0441\u043a\u0438\u0439")
        utf16 = settings.parse(settings._decode(Raw(b"\xff\xfe" + self.TEXT.encode("utf-16-le"))))
        for values in (ansi, utf16):
            self.assertEqual(values["gemini_key"], "AIzaMINE_0123456789")

    def test_file_held_for_a_moment(self):
        with Held("Simulka_Settings.txt", times=2):
            self.assertTrue(settings.set_value("language", "Polish"))
        self.assertEqual(settings.load()["groq_key"], "gsk_FAKEKEY_0123456789")

    def test_file_that_stays_held_is_not_changed(self):
        settings.load()
        before = self.raw()
        for kind in ("read", "replace"):
            core._waited[:] = [0.0, 0.0]
            with self.subTest(kind=kind), Held("Simulka_Settings.txt", kinds=(kind,)):
                start = time.time()
                self.assertIs(settings.set_value("language", "Polish"), False)
                self.assertLess(time.time() - start, 0.45)
                self.assertEqual(settings.load()["gemini_key"], "AIzaFAKEKEY_0123456789")   # as read before
            self.assertEqual(self.raw(), before)
            self.assertFalse(os.path.exists(settings.path() + ".tmp"))

    def test_reading_often_neither_waits_nor_fills_the_log(self):
        with Held("Simulka_Settings.txt"):
            start = time.time()
            for _ in range(300):
                settings.load()
            self.assertLess(time.time() - start, 0.45)
        self.assertEqual(self.log().count("could not read"), 1)

    def test_errors_log_never_holds_the_keys(self):
        self.assertIs(settings.set_value("language", "\ud800"), False)
        self.assertIn("could not write", self.log())
        self.assertNotIn("AIzaFAKEKEY", self.log())


class ModelNameTests(Base):
    """SIM-051: a model name in the player's file only counts if the player chose it."""
    # Every model name that any version of the mod had as its default. Add new ones, never remove any.
    EVER = {"gemini_model": ["gemini-3.1-flash-lite"], "groq_model": ["openai/gpt-oss-20b"],
            "ollama_model": ["gemma4:e4b"], "zai_model": ["glm-4.7-flash"],
            "gigachat_model": ["GigaChat-3-Ultra"], "free_model": ["gpt-oss-120b"]}
    KEYS = ("gemini_key = AIzaMINE_0123456789\ngroq_key = gsk_MINE_0123456789\nzai_key = zai_MINE_0123456789\n"
            "gigachat_key = giga_MINE_0123456789\nuse_free_server = yes\n")

    def put(self, text):
        with open(settings.path(), "w", encoding="utf-8") as fh:
            fh.write(self.KEYS + text)

    def text(self):
        with open(settings.path(), encoding="utf-8") as fh:
            return fh.read()

    def models(self):
        return [p["model"] for p in self.provs()]

    def next_version(self):
        """A later version of the mod, with a new default for every model."""
        new = {k: "new-" + k for k in self.EVER}
        old = {k: tuple(v) for k, v in self.EVER.items()}
        return mock.patch.dict(settings.DEFAULTS, new), mock.patch.dict(settings.OLD_MODELS, old)

    def test_no_old_default_is_forgotten(self):
        self.assertEqual(set(self.EVER), {k for k in settings.DEFAULTS if k.endswith("_model")})
        self.assertEqual(set(self.EVER), set(settings.OLD_MODELS))
        for key, names in self.EVER.items():
            self.assertIn(settings.DEFAULTS[key], names,
                          "%s has a new default: ADD it to EVER here, and keep the old ones" % key)
            for name in names:
                if name != settings.DEFAULTS[key]:
                    self.assertIn(name, settings.OLD_MODELS[key],
                                  "%s: players' files still hold this old default" % key)

    def test_new_defaults_reach_old_files(self):
        written = "".join("%s = %s\n" % (k, v[0]) for k, v in self.EVER.items())
        empty = "".join("%s =\n" % k for k in self.EVER)
        defaults, old = self.next_version()
        with defaults, old:
            for text in (written, empty, ""):
                self.put(text)
                self.assertEqual(self.models(), ["new-" + k for k in (
                    "gemini_model", "groq_model", "zai_model", "gigachat_model", "free_model", "ollama_model")])
                self.assertEqual(self.text(), self.KEYS + text)          # only read

    def test_unchanged_models_are_not_fixed_in_the_file(self):
        self.put("".join("%s = %s\n" % (k, v[0]) for k, v in self.EVER.items()))
        self.assertTrue(settings.set_value("language", "Polish"))
        for key, names in self.EVER.items():
            self.assertIn("\n# %s = %s\n" % (key, names[0]), self.text())
            self.assertNotIn(key, settings.parse(self.text()))
        defaults, old = self.next_version()
        with defaults, old:
            self.assertEqual(settings.load()["gemini_model"], "new-gemini_model")
        os.remove(settings.path())
        settings.load()                                                 # a new player's file
        self.assertFalse([k for k in settings.parse(self.text()) if k.endswith("_model")])

    def test_chosen_models_and_backups_are_kept(self):
        mine = "".join("%s = my-%s\n" % (k, k) for k in self.EVER)
        self.put(mine + "free_backup_models = one, two\nmemory_lines = 40\n")
        settings.set_value("language", "Polish")
        settings.set_value("thoughts", "off")
        defaults, old = self.next_version()
        with defaults, old:
            settings.set_value("language", "English")
            s = settings.load()
        for key in self.EVER:
            self.assertEqual(s[key], "my-" + key)
            self.assertEqual(self.text().count(key + " = "), 1)
        self.assertEqual((s["free_backup_models"], s["memory_lines"]), ("one, two", "40"))


    def test_one_chosen_model_among_unchanged_ones(self):
        """Also what an older version of the mod reads from the file: no empty and no missing names."""
        self.put("gemini_model = gemini-2.5-flash\ngroq_model = openai/gpt-oss-20b\n")
        self.assertTrue(settings.set_value("thoughts", "off"))
        old_mod = dict(settings.DEFAULTS, **settings.parse(self.text()))
        for s in (old_mod, settings.load()):
            self.assertEqual({k: s[k] for k in self.EVER},
                             dict({k: v[0] for k, v in self.EVER.items()}, gemini_model="gemini-2.5-flash"))
            self.assertEqual((s["gemini_key"], s["gigachat_key"]), ("AIzaMINE_0123456789", "giga_MINE_0123456789"))
        defaults, old = self.next_version()
        with defaults, old:
            self.assertEqual(self.models()[:2], ["gemini-2.5-flash", "new-groq_model"])


class UsageFileTests(Base):
    """SIM-053: whatever is wrong with usage.json, the player sees the AI's answer."""

    def check(self, logged=1):
        ai.CHAIN.__init__()
        log = os.path.join(core.data_dir(), "errors.log")
        if os.path.exists(log):
            os.remove(log)
        for n in range(1, 4):
            core._waited[:] = [0.0, 0.0]
            resp = ai.chat(chat_request())
            self.assertEqual((resp["ok"], resp.get("reply")), (True, "Reply from gemini"))
            self.assertTrue(ai.think({"save_id": "s", "sim": {"id": "2", "name": "Mia"}})["ok"])
            self.assertEqual(ai.CHAIN.status(self.provs())[0]["used_today"], 2 * n)
        self.assertIn("Gemini: works", ai.test_connection()["info"])
        with open(log, encoding="utf-8") as fh:
            self.assertEqual(fh.read().count("usage.json can't be used"), logged)

    def test_held(self):
        for kinds in (("read", "write", "replace"), ("replace",)):
            with open(ai.CHAIN._usage_path(), "w") as fh:
                fh.write("{}")
            with self.subTest(kinds=kinds), Held("usage.json", kinds=kinds):
                self.check()

    def test_cant_be_written(self):
        os.makedirs(ai.CHAIN._usage_path())            # a folder with that name
        self.check()

    def test_other_shapes(self):
        today = time.strftime("%Y-%m-%d")
        for text in ("[]", "[1]", "5", '"x"', "null", '{"day": "%s"}' % today, '{"day": "%s", "counts": []}' % today,
                     '{"day": "%s", "counts": {"Gemini": "x"}}' % today, '{"counts": {}}', "{oops", "[" * 100000):
            with self.subTest(text=text[:40]):
                with open(ai.CHAIN._usage_path(), "w") as fh:
                    fh.write(text)
                ai.CHAIN.__init__()
                self.assertEqual(ai.CHAIN.status(self.provs())[0]["used_today"], 0)
                resp = ai.chat(chat_request())
                self.assertEqual((resp["ok"], resp.get("reply")), (True, "Reply from gemini"))
                ai.CHAIN.__init__()                    # the file is good again
                self.assertEqual(ai.CHAIN.status(self.provs())[0]["used_today"], 1)


class HeldMemoryTests(Base):
    """SIM-045: a memory file that can't be read must never be replaced by an emptier one."""

    def setUp(self):
        super(HeldMemoryTests, self).setUp()
        core._waited[:] = [0.0, 0.0]
        for save in ("1", "household_9"):
            self.remember(save)

    def remember(self, save):
        ai.add_note(save, "2", "old note " + save)
        ai.add_thought(save, "2", "old thought")
        ai.put_pair(save, "1", "2", {"summary": "They met.", "log": [{"who": "A", "text": "old", "t": 1}]})

    def files(self, *parts):
        out = {}
        for folder, _, names in os.walk(os.path.join(core.data_dir(), "memory", *parts)):
            for name in names:
                if name == ai.OWES:                 # not memory: only says what is still to be copied
                    continue
                with open(os.path.join(folder, name), "rb") as fh:
                    out[os.path.relpath(os.path.join(folder, name), core.data_dir())] = fh.read()
        return out

    def test_notes(self):
        before = self.files()
        for kind in ("read", "replace"):
            with self.subTest(kind=kind), Held("notes.json", kinds=(kind,)):
                for change in (lambda: ai.add_note("1", "2", "new"), lambda: ai.clear_notes("1", "2")):
                    core._waited[:] = [0.0, 0.0]
                    start = time.time()
                    self.assertRaises(OSError, change)
                    self.assertLess(time.time() - start, 0.45)
            self.assertEqual(self.files(), before)
        core._waited[:] = [0.0, 0.0]
        with Held("notes.json", times=2):
            ai.add_note("1", "2", "new")
        self.assertEqual(ai.get_notes("1")["sims"]["2"], ["old note 1", "new"])

    def test_many_held_files_dont_freeze_the_game(self):
        for n in range(20):
            ai.put_pair("1", "2", str(100 + n), {"summary": "", "log": []})
        with Held(".json"):
            start = time.time()
            self.assertEqual(ai.recent_talks("1", "2", pairs=20), [])
            self.assertLess(time.time() - start, 0.45)

    def test_sims_still_talk_and_think(self):
        before = self.files()
        for kind in ("read", "replace"):
            with self.subTest(kind=kind), Held(".json", kinds=(kind,), but="usage.json"):
                resp = ai.chat(dict(chat_request(), save_id="1"))
                self.assertEqual((resp["ok"], resp["reply"]), (True, "Reply from gemini"))
                resp = ai.think({"save_id": "1", "sim": {"id": "2", "name": "Mia"}})
                self.assertTrue(resp["ok"], resp)
            self.assertEqual(self.files(), before)

    def test_undo(self):
        before = self.files()
        with Held("pair_1_2.json"):
            self.assertRaises(OSError, ai.undo_pair, "1", "1", "2")
        self.assertEqual(self.files(), before)

    def test_damaged_file_is_kept(self):
        folder = os.path.join(core.data_dir(), "damaged")
        notes = ai._notes_path("1")
        broken = (b'{"world": ["half', b"", b'{"world": ["\xcf\xf0\xe8"]}')
        for raw in broken:
            with open(notes, "wb") as fh:
                fh.write(raw)
            for _ in range(3):                      # read often, kept once
                self.assertEqual(ai.get_notes("1"), {"world": [], "sims": {}})
            ai.add_note("1", "2", "new")
            self.assertEqual(ai.get_notes("1")["sims"]["2"], ["new"])
        kept = []
        for name in sorted(os.listdir(folder)):
            with open(os.path.join(folder, name), "rb") as fh:
                kept.append(fh.read())
        self.assertEqual(kept, list(broken))

    def test_damaged_file_that_cant_be_copied_is_not_replaced(self):
        with open(ai._notes_path("1"), "wb") as fh:
            fh.write(b"{oops")
        with Held("damaged", kinds=("write",)):
            self.assertRaises(OSError, ai.add_note, "1", "2", "new")
        with open(ai._notes_path("1"), "rb") as fh:
            self.assertEqual(fh.read(), b"{oops")

    def test_save_as_while_a_file_is_held(self):
        """The new slot gets everything later, also when something new was written there meanwhile."""
        for name in ("notes.json", "thoughts.json", "pair_1_2.json"):
            for source in ("1", "household_9"):
                with self.subTest(name=name, source=source):
                    new = "5%s%s" % (source[-1], name[:4])
                    if not ai._has_memory(ai._save_dir(source)):    # retired after the case before
                        self.remember(source)
                    with Held(name):
                        ai.follow_save(source, [new], ["1", "2"])
                    self.assertFalse(ai._has_memory(ai._save_dir(new)))     # no half copy
                    self.assertTrue(ai._has_memory(ai._save_dir(source)))   # not retired
                    ai.add_note(new, "2", "meanwhile")
                    ai.carry_over_memory(new, new)
                    self.assertEqual(ai.get_notes(new)["sims"]["2"], ["old note " + source, "meanwhile"])
                    self.assertEqual(ai.get_pair(new, "1", "2")["summary"], "They met.")
                    self.assertEqual(ai.get_thoughts(new, "2"), ["old thought"])

    def notes_of(self, save):
        return ai.get_notes(save)["sims"].get("2", [])

    def names(self):
        return sorted(n for n in os.listdir(os.path.join(core.data_dir(), "memory")) if n.startswith("save_"))

    def test_first_slot_replaced_while_it_is_still_needed(self):
        """Held during both saves: the late copy is what the first game had, and the spare is kept till then."""
        ai.add_note("9", "9001", "another game")
        with Held("save_1" + os.sep):
            ai.follow_save("1", ["5"], ["1", "2"])
            ai.follow_save("9", ["1"], ["9001"])
            self.assertEqual(ai.get_notes("1")["sims"], {"9001": ["another game"]})
            ai.add_note("9", "9001", "more")
            ai.follow_save("9", ["1"], ["9001"])               # and once more
        self.assertEqual(ai.get_notes("1")["sims"], {"9001": ["another game", "more"]})
        ai.carry_over_memory(None, "5")
        self.assertEqual(self.notes_of("5"), ["old note 1"])
        self.assertNotIn("9001", ai.get_notes("5")["sims"])
        self.assertFalse([n for n in self.names() if "." in n], self.names())

    def test_first_slot_played_before_the_late_copy(self):
        """What is written in the first slot after "Save As" stays out of the second one."""
        with Held("notes.json", kinds=("read",)):
            ai.follow_save("1", ["5"], ["1", "2"])
            self.assertRaises(OSError, ai.carry_over_memory, "5", "1")
            ai.add_thought("1", "2", "only in the first")
        ai.carry_over_memory("1", "1")
        ai.carry_over_memory("1", "5")
        self.assertEqual(self.notes_of("1"), ["old note 1"])
        self.assertEqual(self.notes_of("5"), ["old note 1"])
        self.assertIn("only in the first", ai.get_thoughts("1", "2"))
        self.assertEqual(ai.get_thoughts("5", "2"), ["old thought"])

    def test_written_in_a_replaced_slot_before_the_old_memory_is_put_away(self):
        ai.add_note("5", "9001", "another game")
        with Held("save_5" + os.sep):
            ai.follow_save("1", ["5"], ["1", "2"])
            ai.add_note("5", "2", "meanwhile")
            self.assertNotIn("9001", ai.get_notes("5")["sims"])
        ai.carry_over_memory(None, "7")                        # any other game may be loaded next
        self.assertEqual(ai.get_notes("5")["sims"], {"2": ["old note 1", "meanwhile"]})
        self.assertEqual(ai.get_notes("5_replaced")["sims"], {"9001": ["another game"]})

    def test_replaced_by_a_game_without_memory(self):
        """An empty slot must not take back what was saved over, by adopt_lost_memory either."""
        for name in os.listdir(os.path.join(core.data_dir(), "memory")):
            shutil.rmtree(os.path.join(core.data_dir(), "memory", name))
        ai.add_note("5", "2", "another branch")
        with Held("save_5" + os.sep):
            ai.follow_save("8", ["5"], ["3"])
            self.assertFalse(ai.adopt_lost_memory("5", ["2"]))
            self.assertEqual(self.notes_of("5"), [])
        self.assertFalse(ai.adopt_lost_memory("5", ["2"]))

    def test_replaced_slot_when_the_late_copy_cant_be_noted_down(self):
        """No half-made folder may count, and the game saved over must not show in its place."""
        def crash(*args):
            raise KeyboardInterrupt()
        shutil.rmtree(ai._save_dir("household_9"))
        ai.add_note("5", "9001", "another game")
        before = self.files()
        with mock.patch.object(ai, "_write_json", crash):
            self.assertRaises(KeyboardInterrupt, ai.follow_save, "1", ["5"], ["1", "2"])
        with mock.patch.object(core, "write_text", crash):
            self.assertRaises(KeyboardInterrupt, ai.follow_save, "1", ["5"], ["1", "2"])
        ai.carry_over_memory(None, "7")
        self.assertEqual(self.files(), before)
        with mock.patch.object(core, "write_text", side_effect=OSError(28, "No space left on device")):
            self.assertFalse(ai.follow_save("1", ["5"], ["1", "2"]))
        self.assertEqual(ai.get_notes("5")["sims"], {})
        self.assertEqual(ai.get_notes("5_replaced")["sims"], {"9001": ["another game"]})
        self.assertTrue(ai.adopt_lost_memory("5", ["1", "2"]))
        self.assertEqual(self.notes_of("5"), ["old note 1"])

    def test_waiting_slot_replaced_when_that_cant_be_noted_down(self):
        """It must not get the memory it waited for: that belongs to the game that was saved over."""
        ai.add_note("9", "9001", "another game")
        with Held("save_1" + os.sep):
            ai.follow_save("1", ["5"], ["1", "2"])
            with mock.patch.object(core, "write_text", side_effect=OSError(28, "No space left on device")):
                ai.follow_save("9", ["5"], ["9001"])
        ai.carry_over_memory(None, "5")
        self.assertEqual(ai.get_notes("5")["sims"], {})
        self.assertEqual(self.notes_of("1"), ["old note 1"])

    def new_folder_held(self):
        """Another program looks into each new numbered folder, so it can't get its name."""
        real = os.rename

        def rename(src, dst, **kwargs):
            if str(src).endswith(".tmp"):
                raise PermissionError(13, "The process cannot access the file", src)
            return real(src, dst, **kwargs)
        return mock.patch("os.rename", rename)

    def test_replaced_slot_when_the_new_folder_cant_get_its_name(self):
        """The slot still gets this game's notes, now or later, and not those of a third save."""
        for source_held in (False, True):
            for sim in ("9001", "2"):                          # another game, another branch of this one
                with self.subTest(source_held=source_held, sim=sim):
                    slot = "5%s%d" % (sim, source_held)
                    ai.add_note(slot, sim, "saved over")
                    ai.add_note("8", "2", "third save")        # newer than save 1
                    core._waited[:] = [0.0, 0.0]
                    with self.new_folder_held(), Held("save_1" + os.sep, times=None if source_held else 0):
                        ai.follow_save("1", [slot], ["1", "2"])
                        self.assertEqual(ai.is_incomplete(slot), source_held)
                        self.assertNotIn("saved over", str(ai.get_notes(slot)))
                    ai.carry_over_memory(None, slot)
                    self.assertEqual(ai.get_notes(slot)["sims"], {"2": ["old note 1"]})
                    self.assertEqual(ai.get_thoughts(slot, "2"), ["old thought"])
                    self.assertEqual(ai.get_notes(slot + "_replaced")["sims"], {sim: ["saved over"]})
                    self.assertFalse([n for n in self.names() if "." in n], self.names())

    def test_crash_when_the_new_folder_cant_get_its_name(self):
        """After any step the slot has its old notes or this game's, or it's empty and can get them."""
        real = {name: getattr(os, name) for name in ("rename", "replace", "remove", "makedirs")}
        memory = os.path.join(core.data_dir(), "memory")
        shutil.rmtree(ai._save_dir("household_9"))             # an empty slot could take that one's too
        ai.add_note("5", "9001", "another game")
        shutil.copytree(memory, memory + "_before")
        for step in range(1, 100):
            shutil.rmtree(memory)
            shutil.copytree(memory + "_before", memory)
            core._waited[:] = [9e9, time.monotonic()]          # no second tries, so the steps are the same
            left = [step]

            def counted(name):
                def call(*args, **kwargs):
                    left[0] -= 1
                    if left[0] <= 0:
                        raise KeyboardInterrupt()
                    if name == "rename" and str(args[0]).endswith(".tmp"):
                        raise PermissionError(13, "The process cannot access the file", args[0])
                    return real[name](*args, **kwargs)
                return mock.patch.object(os, name, call)
            with counted("rename"), counted("replace"), counted("remove"), counted("makedirs"):
                try:
                    ai.follow_save("1", ["5"], ["1", "2"])
                    crashed = False
                except KeyboardInterrupt:
                    crashed = True
            ai.carry_over_memory(None, "5")
            ai.adopt_lost_memory("5", ["1", "2"])
            with self.subTest(step=step):
                self.assertIn(ai.get_notes("5")["sims"], ({"2": ["old note 1"]},) if not crashed else
                              ({"2": ["old note 1"]}, {"9001": ["another game"]}))
            if not crashed:
                break
        self.assertFalse(crashed)
        self.assertGreater(step, 5)

    def test_players_own_copy_named_like_a_first_version(self):
        """The mod never makes a save_1.1: that's the player's own, neither read nor touched."""
        ai._write_json(os.path.join(core.data_dir(), "memory", "save_1.1", "notes.json"),
                       {"world": [], "sims": {"2": ["my backup"]}})
        before = self.files("save_1.1")
        self.assertEqual(self.notes_of("1"), ["old note 1"])
        ai.add_note("1", "2", "more")
        ai.follow_save("1", ["5"], ["1", "2"])
        ai.follow_save("5", ["1"], ["1", "2"])
        for save in ("1", "5"):
            self.assertEqual(self.notes_of(save), ["old note 1", "more"])
        self.assertEqual(self.files("save_1.1"), before)

    def test_number_already_taken_by_a_file(self):
        ai.add_note("5", "9001", "another game")
        taken = os.path.join(core.data_dir(), "memory", "save_5.2")
        with open(taken, "wb") as fh:
            fh.write(b"mine")
        ai.follow_save("1", ["5"], ["1", "2"])
        self.assertEqual(self.notes_of("5"), ["old note 1"])
        self.assertTrue(os.path.isfile(taken))

    def test_saved_on_while_the_copy_waits(self):
        """1 to 5 to 6 to 1, all while held: every slot gets the notes."""
        with Held(os.path.join("save_1", "notes.json")):
            for old, new in (("1", "5"), ("5", "6"), ("6", "1")):
                ai.follow_save(old, [new], ["1", "2"])
        ai.carry_over_memory(None, "6")
        for save in ("1", "5", "6"):
            self.assertEqual(self.notes_of(save), ["old note 1"])
        self.assertFalse([n for n in self.names() if "." in n], self.names())

    def test_newest_numbered_folder_is_read_and_becomes_the_save(self):
        for number in (2, 9, 10):
            ai._write_json(os.path.join(ai.core.data_dir(), "memory", "save_1.%d" % number, "notes.json"),
                           {"world": [], "sims": {"2": ["version %d" % number]}})
        self.assertEqual(self.notes_of("1"), ["version 10"])
        ai.carry_over_memory(None, "1")
        self.assertEqual(self.notes_of("1"), ["version 10"])
        self.assertFalse([n for n in self.names() if "." in n], self.names())

    def test_many_saves_while_another_slots_late_copy_file_is_held(self):
        """Numbered folders may pile up meanwhile; afterwards they are all gone."""
        ai.add_note("5", "2", "another branch")
        ai.add_note("3", "9001", "another game")
        with open(os.path.join(ai._save_dir("3"), ai.OWES), "wb") as fh:
            fh.write(b"{}")
        with Held(os.path.join("save_3", ai.OWES)):
            for _ in range(11):
                ai.follow_save("1", ["5"], ["1", "2"])
                self.assertEqual(self.notes_of("5"), ["old note 1"])
        ai.carry_over_memory(None, "7")
        self.assertEqual(self.notes_of("5"), ["old note 1"])
        self.assertEqual(self.notes_of("1"), ["old note 1"])
        self.assertEqual(ai.get_notes("3")["sims"], {"9001": ["another game"]})
        self.assertFalse([n for n in self.names() if "." in n], self.names())

    def test_new_game_saved_while_held(self):
        """Its slot and the autosave slot both get the memory; only then is it retired."""
        with Held(os.path.join("save_household_9", "notes.json")):
            ai.follow_save("household_9", ["5", "90"], ["1", "2"])
            self.assertRaises(OSError, ai.carry_over_memory, "5", "5", "9")
        ai.carry_over_memory("5", "5", "9")
        for save in ("5", "90"):
            self.assertEqual(self.notes_of(save), ["old note household_9"])
        self.assertNotIn("save_household_9", self.names())

    def test_held_slot_may_be_this_same_game(self):
        """Whose memory the slot has can't be read: found out later (SIM-042: its own must not be replaced)."""
        ai.add_note("5", "2", "its own")
        ai.add_note("6", "9001", "another game")
        for slot, expected in (("5", {"2": ["its own", "old note household_9"]}), ("6", {"2": ["old note household_9"]})):
            with self.subTest(slot=slot):
                if not ai._has_memory(ai._save_dir("household_9")):
                    self.remember("household_9")
                with Held("save_%s%s" % (slot, os.sep)):
                    ai.follow_save("household_9", [slot], ["1", "2"])
                    self.assertNotIn("9001", ai.get_notes(slot)["sims"])
                ai.carry_over_memory(None, slot)
                notes = ai.get_notes(slot)["sims"]
                self.assertEqual({k: sorted(v) for k, v in notes.items()}, expected)

    def test_carry_over_while_a_file_is_held(self):
        before = self.files()
        for old, household in ((None, "9"), ("1", None)):
            with self.subTest(old=old), Held("notes.json"):
                self.assertRaises(OSError, ai.carry_over_memory, old, "6", household)
            self.assertEqual(self.files(), before)
        ai.carry_over_memory("6", "6", "9")
        self.assertEqual(ai.get_notes("6")["sims"]["2"], ["old note 1", "old note household_9"])

    def test_leftovers_wait_until_they_can_be_read(self):
        ai.add_note("1_replaced", "2", "pushed aside")
        for held, change in (("save_1_replaced", lambda: ai.recover_memory("1", ["2"])),
                             ("recover.json", lambda: ai.recover_memory("1", ["2"])),
                             ("notes.json", lambda: ai.adopt_lost_memory("8", ["2"])),
                             ("save_1" + os.sep, lambda: ai._merge_memory(ai._save_dir("household_9"), ai._save_dir("1")))):
            before = self.files("save_1")
            with self.subTest(held=held), Held(held, kinds=("read",)):
                self.assertRaises(OSError, change)
            self.assertEqual(self.files("save_1"), before)
            self.assertFalse(ai._has_memory(ai._save_dir("8")))
        self.assertTrue(ai.recover_memory("1", ["2"]))
        self.assertIn("pushed aside", ai.get_notes("1")["sims"]["2"])


class ChainTests(Base):
    def test_gemini_first(self):
        text, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(used, "Gemini")
        self.assertEqual(fake_ai.CALLS[0][1]["model"], "gemini-3.1-flash-lite")

    def test_fallback_order_and_pause(self):
        fake_ai.BEHAVIOUR["gemini"] = "429day"
        _, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(used, "Groq")
        self.assertGreater(ai.CHAIN.status(self.provs())[0]["paused_for"], 1000)
        del fake_ai.CALLS[:]
        ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual([c[0] for c in fake_ai.CALLS], ["groq"])
        fake_ai.BEHAVIOUR["groq"] = "500"
        _, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(used, "Ollama")

    def test_all_fail_gives_readable_message(self):
        fake_ai.BEHAVIOUR.update(gemini="401", groq="429day", ollama="500")
        with self.assertRaises(ai.ProviderError) as cm:
            ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        msg = str(cm.exception)
        self.assertIn("Gemini key looks wrong", msg)
        self.assertIn("Groq free limit reached", msg)

    def test_no_keys_message(self):
        with self.assertRaises(ai.ProviderError) as cm:
            ai.CHAIN.complete([], [])
        self.assertIn("Simulka AI > Settings", str(cm.exception))

    def test_retry_without_json_mode_on_400(self):
        fake_ai.BEHAVIOUR["gemini"] = "400json"
        _, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(used, "Gemini")
        self.assertIn("response_format", fake_ai.CALLS[0][1])
        self.assertNotIn("reasoning_effort", fake_ai.CALLS[1][1])

    def test_secure_connections_available(self):
        self.assertEqual(ai.capabilities()["secure"], "ok")


class BusyTests(Base):
    def posts(self, name):
        return [c[1]["model"] for c in fake_ai.CALLS if c[0] == name and "model" in c[1]]

    def test_short_overload_is_retried_on_the_same_model(self):
        calls = {"n": 0}
        real = ai.call_provider

        def flaky(prov, *a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ai.ProviderError("HTTP 503", status=503)
            return real(prov, *a, **k)
        ai.call_provider = flaky
        try:
            _, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        finally:
            ai.call_provider = real
        self.assertEqual(used, "Gemini")
        self.assertEqual(calls["n"], 2)

    def test_busy_main_model_switches_to_another_flash_model(self):
        fake_ai.BEHAVIOUR["gemini"] = "503main"
        text, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(used, "Gemini")
        # 3 tries on the main model, then the best other text "flash" model the key can use
        self.assertEqual(self.posts("gemini"), ["gemini-3.1-flash-lite"] * 3 + ["gemini-2.5-flash"])
        self.assertEqual(ai.alternative_models(self.provs()[0], limit=5),
                         ["gemini-2.5-flash", "gemini-flash-latest", "gemini-3.5-flash-preview"])
        del fake_ai.CALLS[:]
        ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(self.posts("gemini"), ["gemini-2.5-flash"])   # remembered for a while
        self.assertFalse([c for c in fake_ai.CALLS if "GET" in c[1]])  # model list cached

    def test_everything_busy_falls_back_to_groq_then_explains(self):
        fake_ai.BEHAVIOUR["gemini"] = "503"
        _, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(used, "Groq")
        ai.CHAIN.__init__()
        self.write_settings(groq="", ollama="no")
        with self.assertRaises(ai.ProviderError) as cm:
            ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        msg = str(cm.exception)
        self.assertIn("Gemini is overloaded right now", msg)
        self.assertIn("add a free backup", msg)

    MAIN, KEPT, SECOND = "gemini-3.1-flash-lite", "gemini-2.5-flash", "gemini-flash-latest"

    def with_kept_backup(self, **codes):
        """Gemini's main model was busy, so KEPT is asked first. Now the models answer like this."""
        fake_ai.BEHAVIOUR["gemini"] = "503main"
        ai.CHAIN.__init__()
        ai._alt_model.clear()
        ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(ai._alt_model["Gemini"][0], self.KEPT)
        del fake_ai.CALLS[:]
        fake_ai.BEHAVIOUR["gemini"] = "models:" + ",".join(
            "%s=%s" % (getattr(self, k), v) for k, v in sorted(codes.items()))

    def test_kept_backup_that_fails_gives_way_to_the_main_model(self):
        """SIM-052"""
        for code, asked in (("429", 1), ("404", 1), ("400", 2), ("503", 1), ("garbled", 1), ("empty", 2)):
            with self.subTest(code=code):
                self.with_kept_backup(KEPT=code)
                self.assertEqual(ai.chat(chat_request())["provider"], "Gemini")
                self.assertEqual(self.posts("gemini"), [self.KEPT] * asked + [self.MAIN])   # 400: once more, plain
                del fake_ai.CALLS[:]
                ai.chat(chat_request())
                self.assertEqual(self.posts("gemini"), [self.MAIN])
                self.assertEqual(ai.CHAIN.cooldown_until, {})

    def test_then_the_other_backups(self):
        for main, tries in (("503", 2), ("429", 1), ("404", 1)):
            with self.subTest(main=main):
                self.with_kept_backup(KEPT="429", MAIN=main)
                self.assertEqual(ai.chat(chat_request())["provider"], "Gemini")
                self.assertEqual(self.posts("gemini"), [self.KEPT] + [self.MAIN] * tries + [self.SECOND])
                self.assertEqual(ai._alt_model["Gemini"][0], self.SECOND)

    def test_busy_kept_backup_is_asked_once_more_at_the_end(self):
        self.with_kept_backup(KEPT="503", MAIN="503")
        with mock.patch.object(fake_ai, "MODELS", ["models/" + self.MAIN, "models/" + self.KEPT]):
            ai._model_list.clear()
            ai.chat(chat_request())
        self.assertEqual(self.posts("gemini"), [self.KEPT, self.MAIN, self.MAIN, self.KEPT])

    def test_waiting_doesnt_grow(self):
        self.with_kept_backup(KEPT="429", MAIN="503")
        ai.RETRY_DELAYS[:] = [1.5, 3.0]
        with mock.patch.object(ai.time, "sleep") as sleep:
            ai.chat(chat_request())
        self.assertEqual([c[0][0] for c in sleep.call_args_list], [3.0])

    def test_errors_that_hit_every_model_dont_ask_more(self):
        for code, asked in (("401", 1), ("403", 1), ("key", 2), ("refused", 1)):
            with self.subTest(code=code):
                self.with_kept_backup(KEPT=code)
                self.assertEqual(ai.chat(chat_request())["provider"], "Groq")
                self.assertEqual(self.posts("gemini"), [self.KEPT] * asked)
                self.assertEqual(ai._alt_model["Gemini"][0], self.KEPT)
        self.with_kept_backup()
        self.write_settings(extra="gemini_url = http://127.0.0.1:1/gemini\n")
        with mock.patch.object(ai, "_http_json", side_effect=ai._http_json) as sent:
            self.assertEqual(ai.chat(chat_request())["provider"], "Groq")
        self.assertEqual([c[0][1]["model"] for c in sent.call_args_list], [self.KEPT, "openai/gpt-oss-20b"])

    def test_kept_backup_that_takes_too_long(self):
        self.with_kept_backup(MAIN="503")
        from simulka import web
        real_send = ai._http_json

        def send(url, payload, headers, timeout):
            if payload["model"] == self.KEPT:
                e = web.WebError("took too long")
                e.reached = True
                with mock.patch.object(web, "request", side_effect=e):
                    return real_send(url, payload, headers, timeout)
            return real_send(url, payload, headers, timeout)
        with mock.patch.object(ai, "_http_json", send):
            self.assertEqual(ai.chat(chat_request())["provider"], "Gemini")
        self.assertEqual(self.posts("gemini"), [self.MAIN, self.MAIN, self.SECOND])

    def test_kept_backup_that_really_hangs(self):
        """The same through a real connection: the server takes the question and never answers."""
        self.with_kept_backup(KEPT="hang")
        prov = dict(self.provs()[0], timeout=0.3)
        self.assertIn("Gemini", ai.CHAIN.complete([prov], [{"role": "user", "content": "x"}])[1])
        self.assertEqual(self.posts("gemini"), [self.KEPT, self.MAIN])
        self.assertNotIn("Gemini", ai._alt_model)

    def test_busy_main_model_with_backups_at_their_limit_is_only_busy(self):
        self.write_settings(groq="", ollama="no")
        for kept in (False, True):
            with self.subTest(kept=kept):
                self.with_kept_backup()
                if not kept:
                    ai._alt_model.clear()
                fake_ai.BEHAVIOUR["gemini"] = "models:%s=503,%s" % (self.MAIN, ",".join(
                    m[len("models/"):] + "=429" for m in fake_ai.MODELS if self.MAIN not in m))
                resp = ai.chat(chat_request())
                self.assertIn("Gemini is overloaded right now", resp["error"])
                self.assertNotIn("limit", resp["error"])
                self.assertLessEqual(ai.CHAIN.status(self.provs())[0]["paused_for"], 20)
                self.assertLessEqual(len(self.posts("gemini")), 5)

    def test_busy_message_in_russian(self):
        settings.set_value("language", "Russian")
        e = ai.ProviderError("HTTP 503", status=503)
        self.assertEqual(ai.friendly_error("Gemini", e),
                         "Gemini сейчас перегружен (проблема на его серверах, а не с вашим ключом). "
                         "Попробуйте через минуту")


class FreeOptionsTests(Base):
    """Z.ai (a free key that works in Russia and Belarus) and the free server with no key."""

    FREE = ("use_free_server = yes\nfree_model = big-model\n"
            "free_backup_models = small-model, tiny-model\n")

    def posts(self, name):
        return [c[1]["model"] for c in fake_ai.CALLS if c[0] == name and "model" in c[1]]

    def test_order_with_every_option(self):
        self.write_settings(extra="zai_key = zai_FAKEKEY_0123456789\ngigachat_key = %s\n" % fake_ai.GIGA_KEY
                                  + self.FREE)
        self.assertEqual([p["name"] for p in self.provs()],
                         ["Gemini", "Groq", "Z.ai", "GigaChat", "OVHcloud", "Ollama"])

    def test_zai_key_alone_works_with_thinking_off(self):
        self.write_settings(gemini="", groq="", ollama="no", extra="zai_key = zai_FAKEKEY_0123456789\n")
        text, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(used, "Z.ai")
        body = fake_ai.CALLS[-1][1]
        self.assertEqual(body["model"], "glm-4.7-flash")
        self.assertEqual(body["thinking"], {"type": "disabled"})
        self.assertEqual(fake_ai.AUTH[-1], ("zai", "Bearer zai_FAKEKEY_0123456789"))

    def test_free_server_needs_no_key(self):
        self.write_settings(gemini="", groq="", ollama="no", extra=self.FREE)
        _, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(used, "OVHcloud")
        self.assertEqual(fake_ai.AUTH[-1], ("free", None))

    def test_free_server_off_by_default(self):
        self.write_settings(gemini="", groq="", ollama="no")
        self.assertEqual(self.provs(), [])

    def test_free_model_over_its_limit_moves_to_the_next_model(self):
        self.write_settings(gemini="", groq="", ollama="no", extra=self.FREE)
        fake_ai.BEHAVIOUR["free"] = "429:big-model"
        _, used = ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(used, "OVHcloud")
        self.assertEqual(self.posts("free"), ["big-model", "small-model"])   # no waiting on the limit
        del fake_ai.CALLS[:]
        ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertEqual(self.posts("free"), ["small-model"])                # remembered for a while

    def test_blocked_free_server_says_so(self):
        self.write_settings(gemini="", groq="", ollama="no", extra=self.FREE)
        fake_ai.BEHAVIOUR["free"] = "403"
        with self.assertRaises(ai.ProviderError) as cm:
            ai.CHAIN.complete(self.provs(), [{"role": "user", "content": "x"}])
        self.assertIn("OVHcloud isn't available from your internet connection", str(cm.exception))


class EmptyAnswerTests(Base):
    """SIM-043: an AI sometimes answers without saying anything. Ask again."""
    KINDS = ["nothing", "null", "length", "no choices", "filter", "blank", "dots", "{}", "cut"]

    def asked(self, name="gemini"):
        return [c[1] for c in fake_ai.CALLS if c[0] == name and "model" in c[1]]

    def log(self):
        with open(os.path.join(core.data_dir(), "errors.log"), encoding="utf-8") as fh:
            return fh.read()

    def test_every_kind_of_empty_answer_is_asked_again(self):
        for kind in self.KINDS:
            for run, key in ((lambda: ai.chat(chat_request()), "reply"),
                             (lambda: ai.think({"save_id": "s", "sim": {"id": "2", "name": "Mia"}}), "thought")):
                del fake_ai.CALLS[:]
                fake_ai.EMPTY["gemini"] = [kind]
                resp = run()
                self.assertTrue(resp["ok"], (kind, key, resp))
                self.assertIn("from gemini", resp[key], (kind, key))
                self.assertEqual([b["max_tokens"] for b in self.asked()], [4000, 8000], (kind, key))
                self.assertEqual(self.asked("groq"), [])
        self.assertIn("Gemini: empty answer (length), asking again", self.log())
        self.assertEqual(ai.CHAIN.cooldown_until, {})

    def test_then_another_gemini_model_without_staying_on_it(self):
        fake_ai.EMPTY["gemini"] = ["blank"] * 3
        self.assertEqual(ai.chat(chat_request())["reply"], "Reply from gemini")
        main, other = fake_ai.MAIN_MODEL, self.asked()[-1]["model"]
        self.assertEqual([b["model"] for b in self.asked()], [main, main, main, other])
        self.assertNotEqual(main, other)
        ai.chat(chat_request())
        self.assertEqual(self.asked()[-1]["model"], main)

    def test_then_the_next_service(self):
        fake_ai.EMPTY["gemini"] = ["nothing"] * 9
        resp = ai.chat(chat_request())
        self.assertEqual((resp["reply"], resp["provider"]), ("Reply from groq", "Groq"))

    def test_nothing_helps_says_so_and_remembers_nothing(self):
        self.write_settings(groq="", ollama="no")
        for kind, words in (("blank", "sent an empty answer several times"), ("filter", "doesn't want to talk")):
            fake_ai.EMPTY["gemini"] = [kind] * 9
            resp = ai.chat(chat_request())
            self.assertFalse(resp["ok"])
            self.assertIn(words, resp["error"])
            self.assertEqual(ai.get_pair("slot1", "1", "2")["log"], [])

    def test_code_is_never_shown_as_words(self):
        for text in ('{"reply": ""}', "{}", '{"reply": "Hel', "[]", '```json\n{"mood": "sad"}\n```'):
            self.assertEqual(ai.parse_reply(text)["reply"], "", text)
            self.assertEqual(ai.parse_thought(text)["thought"], "", text)
        self.assertEqual(ai.parse_reply("[laughs] Hi!")["reply"], "[laughs] Hi!")
        self.assertEqual(ai.parse_reply('"Sul sul!"')["reply"], "Sul sul!")


class RoomForThinkingTests(Base):
    """SIM-059: Gemini's hidden thinking and its answer share max_tokens."""
    asked, log = EmptyAnswerTests.asked, EmptyAnswerTests.log

    def limits(self, name):
        return [b["max_tokens"] for b in self.asked(name)]

    def test_every_kind_of_request(self):
        for name, key, room in (("gemini", "AIzaFAKEKEY_0123456789", 3200), ("groq", "", 0)):
            self.write_settings(gemini=key, ollama="no", extra="memory_lines = 12\n")
            with self.subTest(name):
                del fake_ai.CALLS[:]
                ai.chat(dict(chat_request(), save_id=name))
                ai.think({"save_id": name, "sim": {"id": "2", "name": "Mia"}})
                self.assertEqual(self.limits(name), [800 + room] * 2)
                del fake_ai.CALLS[:]
                ai.test_connection()
                self.assertEqual(self.limits(name), [200 + room])
                for _ in range(6):
                    ai.chat(dict(chat_request(), save_id=name))
                summaries = [b["max_tokens"] for b in self.asked(name) if "Summarize" in b["messages"][-1]["content"]]
                self.assertEqual(summaries, [600 + room])
                fake_ai.EMPTY[name] = ["length"]
                del fake_ai.CALLS[:]
                ai.test_connection()
                self.assertEqual(self.limits(name), [200 + room, 2 * (200 + room)])
        self.assertEqual({p["name"]: p["timeout"] for p in self.provs()}, {"Groq": 30})
        self.write_settings()
        self.assertEqual(self.provs()[0]["timeout"], 40)

    def reasons(self, choice, **more):
        """What errors.log says about an answer like this."""
        before = len(self.log()) if os.path.exists(os.path.join(core.data_dir(), "errors.log")) else 0
        fake_ai.EMPTY["gemini"] = ["raw:" + json.dumps(dict({"choices": [choice]}, **more))]
        self.assertEqual(ai.chat(chat_request())["reply"], "Reply from gemini")
        lines = self.log()[before:].splitlines()
        self.assertEqual(len(lines), 1, lines)
        return lines[0].partition("] Gemini: ")[2]

    def test_log_says_why_it_ended(self):
        cut = {"message": {"content": '```json\n{"actor_line": "Hi", "reply": "I was ju'}, "finish_reason": "length"}
        usage = {"prompt_tokens": 900, "completion_tokens": 31, "total_tokens": 1700}
        self.assertEqual(self.reasons(cut, usage=usage),
                         "answer cut off (length; tokens: 900 in, 31 out, 1700 total): "
                         '```json {"actor_line": "Hi", "reply": "I was ju, asking again')
        self.assertEqual(self.reasons({"message": {}, "finish_reason": "length"},
                                      usage=dict(usage, completion_tokens_details={"reasoning_tokens": 769})),
                         "empty answer (length; tokens: 900 in, 31 out, 769 thinking, 1700 total), asking again")

    def test_log_with_fields_missing_or_of_another_shape(self):
        text = {"message": {"content": "{}"}}
        self.assertIn("(no reason given): {}", self.reasons(text))
        for usage in (None, [], "many", 5, {}, {"prompt_tokens": "9", "completion_tokens": None, "total_tokens": [1]},
                      {"completion_tokens_details": "x"}, {"total_tokens": True}):
            self.assertIn("(stop): {}", self.reasons(dict(text, finish_reason="stop"), usage=usage))
        for reason in ({"a": "b\nc" * 90}, ["x"], 7, "line\nbreak"):
            line = self.reasons(dict(text, finish_reason=reason), usage={"total_tokens": 5})
            self.assertIn("; tokens: 5 total): {}", line)
            self.assertLess(len(line), 120)

    def many_lines(self, mode, **keys):
        self.write_settings(ollama="no", extra="memory_lines = 12\n", **keys)
        for name in ("gemini", "groq"):
            fake_ai.BEHAVIOUR[name] = mode
        for i in range(7):
            self.assertTrue(ai.chat(chat_request(msg="line %d" % i))["ok"])
        return ai.get_pair("slot1", "1", "2")

    def test_summary_cut_off_is_asked_again(self):
        pair = self.many_lines("cutsummary:5000")
        self.assertEqual((pair["summary"], len(pair["log"])), ("They are old friends who joke a lot.", 10))
        self.assertIn("Gemini: answer cut off (length): They are old friends who, asking again", self.log())

    def test_summary_cut_off_every_time_never_replaces_the_lines(self):
        pair = self.many_lines("cutsummary:99999")
        self.assertEqual((pair["summary"], len(pair["log"])), ("", 12))    # as when the summary fails
        self.assertEqual(pair["log"][-2]["text"], "line 6")
        self.assertIn("summary failed", self.log())
        self.assertEqual(ai.CHAIN.cooldown_until, {})


class CodeInAnswerTests(Base):
    """SIM-054: code is never shown, wherever it starts in the answer."""
    CODE = ['Sure! {"reply": "Hel', "Sure! {'reply': 'Hel", "Sure! {\u201creply\u201d: \u201cHel", 'Hi there! {',
            'Hi there! {"', 'Hi there! {"rep', 'Hi! {reply: "Hel', 'Hi Mia!", "mood": "happy"}', "Hi! \u2018thought\u2019 : ",
            'Hi! [{"a', 'Hi! ["Hello", "you', "Hi! ['Hello', 'you", 'Hi! ["Hel', "Hi! [1, 2", "Here you go:\n```json", "Here:\n```",
            'Here:\n```json\n{"reply": "Hel\n```', '"{\\"reply\\": \\"Hel', '\u041f\u0440\u0438\u0432\u0435\u0442! {"reply": "\u041a\u0430',
            'Hi! {"reply": "a"} {"reply": "b"}', "Hi! {}", 'Hi! "Reply":']
    WORDS = ["[laughs] Hi!", "Hi {sighs} Mia", "I'm sad :{", "So sad :'{ really", "Ugh :-{ PS: call me", 'He said "I miss you :{" again',
             'My reply: "no", my mood: great :]', "She said: 'text me' (at 5:30)", "['tis the season] Ho ho!", "Lots [of] (brackets) =[",
             "\u041c\u043e\u0439 \u043e\u0442\u0432\u0435\u0442: \u00ab\u043d\u0435\u0442\u00bb [\u0441\u043c\u0435\u0451\u0442\u0441\u044f] :)", "\u041e\u043d \u0441\u043a\u0430\u0437\u0430\u043b: \"\u043f\u0440\u0438\u0432\u0435\u0442\" {\u0432\u0437\u0434\u044b\u0445\u0430\u0435\u0442} :{"]

    def test_which_texts_are_code(self):
        for text in self.CODE:
            for wrap in (lambda x, key: x, lambda x, key: json.dumps({key: x})):
                self.assertEqual(ai.parse_reply(wrap(text, "reply"))["reply"], "", text)
                self.assertEqual(ai.parse_thought(wrap(text, "thought"))["thought"], "", text)
        for text in self.WORDS:
            for wrap in (lambda x, key: x, lambda x, key: "Sure!\n```json\n%s\n```" % json.dumps({key: x}),
                         lambda x, key: "Here: %s Enjoy!" % json.dumps({key: x})):
                self.assertEqual(ai.parse_reply(wrap(text, "reply"))["reply"], text)
                self.assertEqual(ai.parse_thought(wrap(text, "thought"))["thought"], text)
        self.assertEqual(ai.parse_reply("```\nHi Mia!\n```")["reply"], "Hi Mia!")
        self.assertEqual(ai.parse_reply('{"reply": {"text": "Hi"}}')["reply"], "")
        self.assertEqual(ai.parse_reply('{"actor_line": " ", "reply": "Hi"}')["reply"], "Hi")

    def test_asked_again(self):
        answers = self.CODE + [json.dumps({"actor_line": 'Hi {"a": 1}', "reply": "Hello", "thought": "[]"}),
                               json.dumps({"reply": 'Hi {"mood"', "thought": '```{"a'})]
        for n, text in enumerate(answers):
            for run, key in ((lambda: ai.chat(dict(chat_request(), save_id="code%d" % n)), "reply"),
                             (lambda: ai.think({"save_id": "s", "sim": {"id": "2", "name": "Mia"}}), "thought")):
                with self.subTest(text=text, key=key):
                    fake_ai.EMPTY["gemini"] = ["say:" + text]
                    del fake_ai.CALLS[:]
                    self.assertIn("from gemini", run()[key])
                    self.assertEqual(len(fake_ai.CALLS), 2)

    def test_cut_off_anywhere(self):
        """A good answer, with and without words before it, cut off after every character."""
        good = {"actor_line": "Hi!", "reply": "Hello [laughs] :)", "thought": "Hmm, {sighs} Mom.", "mood": "happy"}
        for before in ("", "Sure! ", "\u041a\u043e\u043d\u0435\u0447\u043d\u043e: "):
            for code in (json.dumps(good), json.dumps(good, indent=2), repr(good)):
                for end in range(1, len(code) + 1):
                    text = before + code[:end]
                    self.assertIn(ai.parse_reply(text)["reply"], ("", good["reply"]), text)
                    self.assertIn(ai.parse_thought(text)["thought"], ("", good["thought"]), text)

    def test_code_typed_by_the_player(self):
        """The AI repeats it as the actor's line; that must not make every answer count as empty."""
        typed = 'What is {"a": 1}?'
        fake_ai.BEHAVIOUR["gemini"] = "say:" + json.dumps({"actor_line": typed, "reply": "No idea!"})
        resp = ai.chat(chat_request(msg=typed))
        self.assertEqual((resp["actor_line"], resp["reply"], resp["provider"]), (typed, "No idea!", "Gemini"))


class GigaChatTests(Base):
    """Sber's GigaChat: a login step first, then an OpenAI-style chat."""
    MSGS = [{"role": "system", "content": "s"}, {"role": "user", "content": "x"}]

    def setUp(self):
        Base.setUp(self)
        self.use_key(fake_ai.GIGA_KEY)

    def use_key(self, key, extra=""):
        self.write_settings(gemini="", groq="", ollama="no", extra="gigachat_key = %s\n%s" % (key, extra))

    def ask(self):
        return ai.CHAIN.complete(self.provs(), self.MSGS, temperature=0.5)

    def models(self):
        return [c[1]["model"] for c in fake_ai.CALLS if c[0] == "giga"]

    def test_logs_in_once_and_talks(self):
        self.assertEqual(self.ask()[1], "GigaChat")
        self.ask()
        self.assertEqual(len(fake_ai.GIGA_LOGINS), 1)
        form, request_id, kind = fake_ai.GIGA_LOGINS[0]
        self.assertEqual((form, kind), ("scope=GIGACHAT_API_PERS", "application/x-www-form-urlencoded"))
        self.assertRegex(request_id, "^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
        self.assertEqual(fake_ai.AUTH[-1], ("giga", "Bearer pass-1"))
        body = fake_ai.CALLS[-1][1]
        self.assertEqual(sorted(body), ["max_tokens", "messages", "model"])    # nothing it may reject
        self.assertEqual(body["model"], "GigaChat-3-Ultra")

    def test_new_login_when_the_pass_gets_old_or_is_refused(self):
        self.ask()
        ai._logins[fake_ai.GIGA_KEY] = ("pass-1", 0)           # 25 minutes later
        self.ask()
        self.assertEqual(fake_ai.AUTH[-1], ("giga", "Bearer pass-2"))
        fake_ai.GIGA_PASSES.clear()                            # refused earlier than expected
        self.ask()
        self.assertEqual(fake_ai.AUTH[-1], ("giga", "Bearer pass-3"))
        self.assertEqual(len(fake_ai.GIGA_LOGINS), 3)

    def test_wrong_key_says_so(self):
        self.use_key("MDEyMzQ1Njc6d3Jvbmc=")
        with self.assertRaises(ai.ProviderError) as cm:
            self.ask()
        self.assertIn("GigaChat key looks wrong", str(cm.exception))
        self.assertEqual(self.models(), [])

    def test_used_up_model_moves_to_the_next(self):
        fake_ai.BEHAVIOUR["giga"] = "402:GigaChat-3-Ultra"
        self.assertEqual(self.ask()[1], "GigaChat")
        self.assertEqual(self.models(), ["GigaChat-3-Ultra", "GigaChat-2-Max"])
        self.use_key(fake_ai.GIGA_KEY, "gigachat_backup_models =\n")
        ai._alt_model.clear()
        with self.assertRaises(ai.ProviderError) as cm:
            self.ask()
        self.assertIn("GigaChat free limit reached", str(cm.exception))

    def test_refused_topic(self):
        fake_ai.BEHAVIOUR["giga"] = "blacklist"
        with self.assertRaises(ai.ProviderError) as cm:
            self.ask()
        self.assertIn("doesn't want to talk about this topic", str(cm.exception))
        self.assertEqual(self.models(), ["GigaChat-3-Ultra"])                # no pointless repeats
        self.assertEqual(ai.CHAIN.cooldown_until, {})                        # and no pause afterwards
        self.use_key(fake_ai.GIGA_KEY, "use_free_server = yes\n")
        self.assertEqual(self.ask()[1], "OVHcloud")                          # another AI may answer

    def test_one_request_at_a_time(self):
        import threading
        fake_ai.BEHAVIOUR["giga"] = "slow"
        threads = [threading.Thread(target=self.ask) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((len(self.models()), fake_ai.RUNNING["most"], len(fake_ai.GIGA_LOGINS)), (3, 1, 1))

    def test_whole_chat_and_connection_check(self):
        resp = ai.chat(chat_request())
        self.assertEqual((resp["reply"], resp["mood"]), ("Reply from giga", "playful"))
        self.assertIn("GigaChat: works", ai.test_connection()["info"])


class ChatTests(Base):
    def test_chat_memory_notes_undo_reset(self):
        resp = ai.chat(chat_request())
        self.assertTrue(resp["ok"])
        self.assertEqual((resp["reply"], resp["actor_line"], resp["mood"], resp["action"]),
                         ("Reply from gemini", "Hi Mia!", "playful", "laugh"))
        resp = ai.chat(chat_request(msg="", style="joke"))
        self.assertEqual(resp["actor_line"], "Why did the chicken cross the road?")
        self.assertEqual(len(ai.get_pair("slot1", "2", "1")["log"]), 4)

        ai.add_note("slot1", "world", "Rainy town")
        ai.add_note("slot1", "2", "Is a spy")
        ai.chat(chat_request(msg="Remember me?"))
        prompt = fake_ai.CALLS[-1][1]["messages"][1]["content"]
        for needle in ("Why did the chicken", "Rainy town", "Mia Chen: Is a spy", "friendship 40/100",
                       'Alex Rivera says to you: "Remember me?"'):
            self.assertIn(needle, prompt)

        self.assertEqual(ai.undo_pair("slot1", "1", "2"), 2)
        self.assertEqual(len(ai.get_pair("slot1", "1", "2")["log"]), 4)
        self.assertTrue(ai.reset_pair("slot1", "1", "2"))
        self.assertEqual(ai.get_pair("slot1", "1", "2")["log"], [])
        ai.clear_notes("slot1", "world")
        self.assertEqual(ai.get_notes("slot1")["world"], [])

    # SIM-056
    def undo_all(self, save="slot1"):
        """What each undo leaves, until there is nothing left."""
        left = []
        while True:
            before = [x["text"] for x in ai.get_pair(save, "1", "2")["log"]]
            removed = ai.undo_pair(save, "1", "2")
            after = [x["text"] for x in ai.get_pair(save, "1", "2")["log"]]
            self.assertEqual(after, before[:len(before) - removed])
            if not removed:
                return left
            left.append(len(after))

    def test_undo_removes_one_exchange(self):
        with mock.patch.object(ai.time, "time", lambda: 1000.0):       # a coarse clock: always the same time
            for said in ("one", "", "", "four"):
                fake_ai.BEHAVIOUR["gemini"] = "say:" + json.dumps({"reply": "answer to %s" % said})
                self.assertTrue(ai.chat(chat_request(msg=said))["ok"])
        self.assertEqual(len(ai.get_pair("slot1", "1", "2")["log"]), 6)
        self.assertEqual(self.undo_all(), [4, 3, 2, 0])

    def test_undo_compared_with_a_simple_model(self):
        """Exchanges of one and two lines in any order, with equal times, also after merging an older copy."""
        import random
        rnd = random.Random(56)
        for _ in range(150):
            clock, sizes = [1000.0], []
            ai.put_pair("slot1", "1", "2", {"summary": "", "log": []})
            with mock.patch.object(ai.time, "time", lambda: clock[0]):
                for n in range(rnd.randint(0, 6)):
                    clock[0] += rnd.choice((0, 0, 1))
                    lines = [{"who": "Alex", "text": "said %d" % n}] if rnd.random() < 0.6 else []
                    lines.append({"who": rnd.choice(("Alex", "Mia")), "text": "answer %d" % n, "mood": "fine"})
                    ai._add_lines("slot1", "1", "2", lines)
                    sizes.append(len(lines))
            pair = ai.get_pair("slot1", "1", "2")
            copy = dict(pair, log=pair["log"][:sum(sizes[:rnd.randint(0, len(sizes))])])
            ai.put_pair("slot1", "1", "2", ai._merge_pair(*rnd.choice(((pair, copy), (copy, pair)))))
            removed = [ai.undo_pair("slot1", "1", "2") for _ in range(len(sizes) + 1)]
            self.assertEqual(removed, sizes[::-1] + [0])

    def test_undo_in_older_conversations(self):
        def said(text, **more):
            return dict({"who": "Alex", "text": text}, **more)

        def answer(text, **more):
            return dict({"who": "Mia", "text": text}, **more)
        fine = {"mood": "fine"}
        for log, left in (
                ([said("a", t=5), answer("b", t=5, **fine), answer("c", t=5, **fine)], [2, 0]),
                ([answer("a", t=5, **fine), said("b", t=5), answer("c", t=5, **fine)], [1, 0]),   # starts in the middle
                ([said("a"), answer("b", **fine), answer("c", **fine), said("d"), answer("e", **fine)], [3, 2, 0]),
                ([said("a", t=5), answer("b", t=5), said("c", t=5), answer("d", t=5), answer("e", t=5)], [4, 2, 0]),
                ([said("a"), answer("b"), answer("c")], [2, 0]),
                ([said("a", t=5), answer("b", t=5), answer("c", t=9)], [2, 0]),
                ([said("a", t=5), dict(said("b", t=5), **fine), dict(said("c", t=5), **fine)], [2, 0]),  # both Sims called Alex
                ([said("a", t=5), answer("b", t=5, **fine), answer("c", t=5), said("d", t=5, **fine)], [2, 0]),
                ([said("a")], [0]), ([], [])):
            with self.subTest(log=log):
                ai.put_pair("slot1", "1", "2", {"summary": "", "log": log})
                self.assertEqual(self.undo_all(), left)

    def test_undo_in_a_merged_conversation(self):
        first = [{"who": "Alex", "text": "a", "t": 5}, {"who": "Mia", "text": "b", "t": 5, "mood": "fine"}]
        alone = [{"who": "Mia", "text": "c", "t": 5, "mood": "sad"}]
        later = [{"who": "Alex", "text": "d", "t": 5}, {"who": "Mia", "text": "e", "t": 5, "mood": "fine"}]
        for one, two in ((first + alone, first + later), (first, first + alone + later)):
            ai.put_pair("slot1", "1", "2", ai._merge_pair({"log": one}, {"log": two}))
            self.assertEqual(self.undo_all(), [3, 2, 0])

    def test_merge_after_forget(self):
        """Also when the late lines are already in a summary; and a summary of unknown age doesn't count."""
        def line(t):
            return {"who": "A", "text": "at %d" % t, "t": t}
        forgotten = {"summary": "", "log": [line(30)], "forgotten": 10.5}
        for other, summary, times in (
                ({"summary": "old", "log": [line(9), line(10), line(20)]}, "", [20, 30]),
                ({"summary": "old", "since": 9, "log": [{"who": "A", "text": "no time"}, line(40)]}, "", [30, 40]),
                ({"summary": "new", "since": 11, "log": [line(20)]}, "new", [20, 30]),
                ({"summary": "new", "since": 11, "log": [line(40)]}, "new", [30, 40]),
                ({"summary": "newer", "log": [line(10)], "forgotten": 10.5}, "newer", [10, 30]),
                ({"summary": "", "log": [], "forgotten": 35}, "", [])):
            for pair in ((forgotten, other), (other, forgotten)):
                with self.subTest(other=other):
                    out = ai._merge_pair(*pair)
                    self.assertEqual((out["summary"], [x["t"] for x in out["log"]]), (summary, times))
                    self.assertEqual(out["forgotten"], other.get("forgotten", 10.5))

    def test_forgotten_talks_dont_take_a_place(self):
        for n in range(3, 9):
            ai.put_pair("slot1", "2", str(n), {"summary": "Talk %d" % n, "log": []})
            os.utime(ai._pair_path("slot1", "2", str(n)), (n, n))
        for n in (6, 7, 8):
            self.assertTrue(ai.reset_pair("slot1", "2", str(n)))
        self.assertEqual([talk[0] for talk in ai.recent_talks("slot1", "2")], ["Talk 5", "Talk 4", "Talk 3"])

    def test_forget_damaged_or_missing(self):
        self.assertFalse(ai.reset_pair("slot1", "1", "2"))
        self.assertFalse(ai._has_memory(ai._save_dir("slot1")))     # it may still get lost memory back
        for raw in ("{oops", "[]"):
            ai.put_pair("slot1", "1", "2", {})
            core.write_text(ai._pair_path("slot1", "1", "2"), raw)
            self.assertTrue(ai.reset_pair("slot1", "1", "2"))
            self.assertEqual(ai.get_pair("slot1", "1", "2")["log"], [])

    def test_language_setting_reaches_prompt(self):
        settings.set_value("language", "Russian")
        ai.chat(chat_request())
        self.assertIn("Write the dialogue in Russian", fake_ai.CALLS[-1][1]["messages"][0]["content"])

    def test_summary(self):
        settings.set_value("memory_lines", "12")
        for i in range(7):
            ai.chat(chat_request(msg="line %d" % i))
        pair = ai.get_pair("slot1", "1", "2")
        self.assertEqual(pair["summary"], "They are old friends who joke a lot.")
        self.assertLessEqual(len(pair["log"]), 12)

    def test_chat_error_is_returned_not_raised(self):
        fake_ai.BEHAVIOUR.update(gemini="500", groq="500", ollama="500")
        resp = ai.chat(chat_request())
        self.assertFalse(resp["ok"])
        self.assertIn("No AI could answer", resp["error"])

    def test_test_connection(self):
        fake_ai.BEHAVIOUR["groq"] = "401"
        info = ai.test_connection()["info"]
        self.assertIn("Gemini: works", info)
        self.assertIn("Groq key looks wrong", info)
        self.assertIn("Ollama: works", info)

    def test_request_that_doesnt_say_allows_no_romance(self):
        """SIM-055: a new way to talk that forgets to say it gets the careful prompt."""
        self.assertIn("Nothing romantic", ai.build_messages(chat_request(), {}, {})[0]["content"])
        self.assertNotIn("Nothing romantic",
                         ai.build_messages(dict(chat_request(), romance=True), {}, {})[0]["content"])

    def test_parse_reply_variants(self):
        self.assertEqual(ai.parse_reply("Just text")["reply"], "Just text")
        r = ai.parse_reply('Sure! {"reply": "Hey", "mood": "ANGRY", "action": "high five"}')
        self.assertEqual((r["reply"], r["mood"], r["action"]), ("Hey", "angry", "high_five"))


class ThoughtTests(unittest.TestCase):
    def test_parse_thought_variants(self):
        p = ai.parse_thought
        self.assertEqual(p('{"thought": "I need a nap.", "mood": "Bored"}'), {"thought": "I need a nap.", "mood": "bored"})
        self.assertEqual(p('```json\n{"thought": "\u00abHmm.\u00bb", "mood": "weird"}\n```'), {"thought": "Hmm.", "mood": "fine"})
        self.assertEqual(p('Sure! {"thought": "Pizza tonight?"}')["thought"], "Pizza tonight?")
        self.assertEqual(p('"Just plain words."'), {"thought": "Just plain words.", "mood": "fine"})
        self.assertEqual(p('{"mood": "sad"}')["thought"], "")

    def test_only_the_last_thoughts_are_kept(self):
        core.set_mod_dir(tempfile.mkdtemp())
        for i in range(10):
            ai.add_thought("s1", 5, "t%d" % i)
        self.assertEqual(ai.get_thoughts("s1", "5"), ["t4", "t5", "t6", "t7", "t8", "t9"])
        self.assertEqual(ai.get_thoughts("s1", "6"), [])


class WorkerTests(unittest.TestCase):
    def test_background_and_fallback(self):
        got = []
        worker.submit(lambda: {"ok": True, "n": 1}, got.append)
        worker.submit(lambda: 1 / 0, got.append)
        worker.wait_all()
        self.assertEqual(len(got), 2)
        self.assertFalse(worker.has_pending())
        self.assertTrue(any(not g["ok"] for g in got))
        worker.THREADS_WORK[0] = False
        try:
            worker.submit(lambda: {"ok": True}, got.append)
            worker.poll()
            self.assertEqual(len(got), 3)
        finally:
            worker.THREADS_WORK[0] = True


class DataOutsideModsTests(unittest.TestCase):
    """Keys and memories live in The Sims 4/SimulkaData, so deleting or replacing the mod
    folder (as players do to update) can't erase them."""

    def setUp(self):
        self.game = os.path.join(tempfile.mkdtemp(), "The Sims 4")
        self.mods = os.path.join(self.game, "Mods")
        self.mod = os.path.join(self.mods, "Simulka")
        self.data = os.path.join(self.game, "SimulkaData")
        os.makedirs(self.mod)

    def old_install(self, key="AIzaOLD_KEY_1234567890"):
        """What 0.12 and older left inside the mod folder."""
        with open(os.path.join(self.mod, "Simulka_Settings.txt"), "w") as fh:
            fh.write("gemini_key = %s\nlanguage = Russian\n" % key)
        mem = os.path.join(self.mod, "SimulkaData", "memory", "save_7")
        os.makedirs(mem)
        with open(os.path.join(mem, "pair_1_2.json"), "w") as fh:
            fh.write('{"log": [{"who": "Mia", "text": "hi"}]}')

    def test_new_install_keeps_data_next_to_the_saves(self):
        core.set_mod_dir(self.mod)
        settings.set_value("gemini_key", "AIzaNEW_KEY_1234567890")
        self.assertEqual(core.data_dir(), self.data)
        self.assertTrue(os.path.exists(os.path.join(self.data, "Simulka_Settings.txt")))
        self.assertEqual(os.listdir(self.mod), [])                 # nothing of the player's in Mods
        self.assertFalse(migrate.take_notice(core.MOVED_MARKER))  # nothing was moved

    def test_update_moves_keys_and_memories_out_of_the_mod_folder(self):
        self.old_install()
        core.set_mod_dir(self.mod)
        s = settings.load()
        self.assertEqual((s["gemini_key"], s["language"]), ("AIzaOLD_KEY_1234567890", "Russian"))
        self.assertEqual(ai.get_pair("7", "2", "1")["log"], [{"who": "Mia", "text": "hi"}])
        self.assertEqual(os.listdir(self.mod), [])                 # moved, not copied
        self.assertTrue(os.path.exists(os.path.join(self.data, "memory", "save_7", "pair_1_2.json")))
        self.assertTrue(migrate.take_notice(core.MOVED_MARKER))   # the player is told once
        self.assertFalse(migrate.take_notice(core.MOVED_MARKER))

    def test_deleting_the_mod_folder_keeps_keys_and_memories(self):
        self.old_install()
        core.set_mod_dir(self.mod)
        settings.load()
        shutil.rmtree(self.mod)                    # the player deletes the old version
        os.makedirs(self.mod)                      # and copies the new one in
        core.set_mod_dir(self.mod)
        self.assertEqual(settings.load()["gemini_key"], "AIzaOLD_KEY_1234567890")
        self.assertEqual(ai.get_pair("7", "2", "1")["log"], [{"who": "Mia", "text": "hi"}])

    def test_settings_written_again_by_an_older_version_are_set_aside(self):
        self.old_install()
        core.set_mod_dir(self.mod)
        settings.load()
        self.old_install(key="AIzaSTRAY_KEY_1234567890")       # an old version ran once more
        core.set_mod_dir(self.mod)
        self.assertEqual(settings.load()["gemini_key"], "AIzaOLD_KEY_1234567890")
        self.assertFalse(os.path.exists(os.path.join(self.mod, "Simulka_Settings.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.mod, "Simulka_Settings (old copy, not used).txt")))

    def test_script_directly_in_mods(self):
        core.set_mod_dir(self.mods)
        self.assertEqual(core.data_dir(), self.data)

    def test_no_mods_folder_falls_back_to_the_mod_folder(self):
        elsewhere = tempfile.mkdtemp()
        core.set_mod_dir(elsewhere)
        self.assertEqual(core.data_dir(), os.path.join(elsewhere, "SimulkaData"))

    def test_simchatter_keys_go_to_the_new_place(self):
        old = os.path.join(self.mods, "SimChatter")
        os.makedirs(old)
        with open(os.path.join(old, "SimChatter_Settings.txt"), "w") as fh:
            fh.write("gemini_key = AIzaOLD_KEY_1234567890\n")
        core.set_mod_dir(self.mod)
        self.assertTrue(migrate.run())
        self.assertEqual(settings.load()["gemini_key"], "AIzaOLD_KEY_1234567890")
        self.assertTrue(os.path.exists(os.path.join(self.data, "Simulka_Settings.txt")))


class MigrationTests(unittest.TestCase):
    """Simulka used to be SimChatter: keys and memories come along, nothing is lost."""

    def setUp(self):
        self.mods = tempfile.mkdtemp()
        self.old = os.path.join(self.mods, "SimChatter")
        self.new = os.path.join(self.mods, "Simulka")
        os.makedirs(os.path.join(self.old, "SimChatterData", "memory", "save_7"))
        os.makedirs(self.new)
        with open(os.path.join(self.old, "SimChatter_Settings.txt"), "w") as fh:
            fh.write("gemini_key = AIzaOLD_KEY_1234567890\nlanguage = Russian\n")
        with open(os.path.join(self.old, "SimChatterData", "memory", "save_7", "pair_1_2.json"), "w") as fh:
            fh.write('{"log": [{"who": "Mia", "text": "hi"}]}')
        with open(os.path.join(self.old, "SimChatterData", "errors.log"), "w") as fh:
            fh.write("old errors\n")
        open(os.path.join(self.old, "SimChatter.ts4script"), "w").close()
        core.set_mod_dir(self.new)

    def test_keys_and_memories_come_along_once(self):
        self.assertTrue(migrate.run())
        s = settings.load()
        self.assertEqual((s["gemini_key"], s["language"]), ("AIzaOLD_KEY_1234567890", "Russian"))
        self.assertEqual(ai.get_pair("7", "2", "1")["log"], [{"who": "Mia", "text": "hi"}])
        self.assertFalse(os.path.exists(os.path.join(self.new, "SimulkaData", "errors.log.old")))
        with open(os.path.join(self.new, "SimulkaData", "errors.log")) as fh:
            self.assertNotIn("old errors", fh.read())
        self.assertTrue(os.path.exists(os.path.join(self.old, "SimChatter_Settings.txt")))  # old untouched
        self.assertTrue(migrate.take_notice())
        self.assertFalse(migrate.take_notice())          # the player is told once
        settings.set_value("language", "English")
        self.assertFalse(migrate.run())                  # never again: Simulka's own settings win
        self.assertEqual(settings.load()["language"], "English")

    def test_old_mod_still_installed_is_noticed(self):
        self.assertTrue(migrate.old_mod_still_installed())
        os.remove(os.path.join(self.old, "SimChatter.ts4script"))
        self.assertFalse(migrate.old_mod_still_installed())

    def test_fresh_install_without_simchatter(self):
        import shutil
        shutil.rmtree(self.old)
        self.assertFalse(migrate.run())
        self.assertFalse(migrate.take_notice())
        self.assertFalse(migrate.old_mod_still_installed())


class CoreTests(unittest.TestCase):
    def test_match_sim(self):
        cands = [{"first": "Bella", "last": "Goth", "nearby": False},
                 {"first": "Bella", "last": "Smith", "nearby": True},
                 {"first": "Don", "last": "Lothario", "nearby": False}]
        t, rest, amb = core.match_sim(["Bella", "Goth", "hi"], cands)
        self.assertEqual((t["last"], rest, amb), ("Goth", ["hi"], []))
        t, rest, _ = core.match_sim(["bella:", "hello"], cands)
        self.assertEqual((t["last"], rest), ("Smith", ["hello"]))
        self.assertIsNone(core.match_sim(["Nobody"], cands)[0])

    def test_find_mod_dir(self):
        p = os.path.join(os.sep, "x", "Mods", "Simulka", "Simulka.ts4script", "simulka", "core.py")
        self.assertEqual(core.find_mod_dir(p), os.path.join(os.sep, "x", "Mods", "Simulka"))


class BubblePackageTests(unittest.TestCase):
    """The "no bubbles" check finds our package and other mods with the same interface file."""

    def test_finds_packages_with_the_same_movie(self):
        ours = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "Simulka_UI.package")
        old, root = core.mod_dir(), tempfile.mkdtemp()
        mods = os.path.join(root, "The Sims 4", "Mods")
        os.makedirs(os.path.join(mods, "Simulka"))
        os.makedirs(os.path.join(mods, "UI"))
        try:
            shutil.copy(ours, os.path.join(mods, "Simulka", "Simulka_UI.package"))
            shutil.copy(ours, os.path.join(mods, "UI", "other.package"))
            t, hi, lo = core.BUBBLE_MOVIE                    # type and group stored once, as many tools do
            index = struct.pack("<III", 3, t, 0) + struct.pack("<II", 1, 2) + b"\0" * 16 + struct.pack("<II", hi, lo) + b"\0" * 16
            head = bytearray(b"DBPF" + b"\0" * 92)
            for at, value in ((36, 2), (44, len(index)), (64, 96)):
                struct.pack_into("<I", head, at, value)
            with open(os.path.join(mods, "UI", "merged.package"), "wb") as fh:
                fh.write(bytes(head) + index)
            with open(os.path.join(mods, "UI", "broken.package"), "wb") as fh:
                fh.write(b"not a package")
            with open(os.path.join(root, "The Sims 4", "GameVersion.txt"), "wb") as fh:
                fh.write(b"\x0e\0\0\x001.130.87.1020")
            core.set_mod_dir(os.path.join(mods, "Simulka"))
            self.assertEqual(core.packages_with_bubble_movie(),
                             ([os.path.join("Simulka", "Simulka_UI.package")],
                              [os.path.join("UI", "merged.package"), os.path.join("UI", "other.package")]))
            self.assertEqual(core.game_version(), "1.130.87.1020")
        finally:
            core.set_mod_dir(old)
            shutil.rmtree(root)


if __name__ == "__main__":
    unittest.main()
