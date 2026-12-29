"""Tests for the mod's AI, settings and memory code (no game needed).

Run:  python -m unittest discover -s tests -v
"""
import os
import shutil
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "mod"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
os.environ.setdefault("SIMULKA_MOD_DIR", tempfile.mkdtemp())

import fake_ai  # noqa: E402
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
        self.assertIn("Simulka AI: Settings", str(cm.exception))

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
                self.assertEqual([b["max_tokens"] for b in self.asked()], [800, 1600], (kind, key))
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
