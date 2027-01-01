# -*- coding: utf-8 -*-
"""Plays the mod the way a player would, against stand-ins for the game's modules.

This checks the mod's own flow (menus, dialogs, buttons, background answers).
It cannot prove the real game behaves identically; that needs an in-game test.
"""
import functools
import gc
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "mod"))
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
MOD_DIR = tempfile.mkdtemp()
os.environ["SIMULKA_MOD_DIR"] = MOD_DIR

import fake_game as g  # noqa: E402  (installs the fake game modules)
import fake_ai  # noqa: E402
try:
    import menu_package  # noqa: E402
except ImportError:     # the code before SIM-057: verify.sh runs these tests on it too
    menu_package = None
from held_files import Held  # noqa: E402

for _name in [m for m in sys.modules if m == "simulka" or m.startswith("simulka.")]:
    del sys.modules[_name]  # load fresh, with the fake game modules in place
import simulka  # noqa: E402,F401  (runs the mod's __init__ like the game does)
from simulka import ai, core, flows, game, interactions, settings  # noqa: E402

core.set_mod_dir(MOD_DIR)
MENU_PACKAGES = [menu_package.package()] if menu_package else []
g.FLAT_CLICKS[0] = menu_package is None


class SlowAI(object):
    """Stands in for ai.call_provider: a request waits until the test answers it."""

    def __init__(self):
        self.changed, self.requests, self.closed = threading.Condition(), [], False

    def __call__(self, prov, messages, *args, **kwargs):
        request = {"text": messages[-1]["content"].rpartition("\nNOW")[2]}
        with self.changed:
            self.requests.append(request)
            self.changed.notify_all()
            self.changed.wait_for(lambda: "answer" in request or self.closed, 20)
        answer = request.get("answer", ai.ProviderError("no answer in this test"))
        if isinstance(answer, Exception):
            raise answer
        return answer

    def asked(self, part):
        return len([r for r in self.requests if part in r["text"]])

    def wait_for(self, part):
        with self.changed:
            assert self.changed.wait_for(lambda: self.asked(part), 5), "nobody asked %s" % part

    def answer(self, part, answer):
        self.wait_for(part)
        with self.changed:
            for r in self.requests:
                if part in r["text"]:
                    r["answer"] = answer
            self.changed.notify_all()

    def close(self):
        with self.changed:
            self.closed = True
            self.changed.notify_all()


class PlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = fake_ai.start()
        cls.port = cls.server.server_address[1]
        g.load_zone()  # the game finishes loading a lot -> menu gets installed

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        g.start_game(*MENU_PACKAGES)
        del getattr(interactions, "_group_noted", [])[:]
        del g.SHOWN[:], g.OUTPUT[:], fake_ai.CALLS[:], g.BALLOONS[:]
        game._bubbles.clear()
        game._bubble_noted.clear()
        game._bubble_misses[0] = 0
        game._bubble_movie[0] = False
        fake_ai.BEHAVIOUR.clear()
        ai.CHAIN.__init__()
        ai.RETRY_DELAYS[:] = [0.0, 0.0]
        self.write_settings()

    def write_settings(self, **kw):
        with open(settings.path(), "w", encoding="utf-8") as fh:
            fh.write(fake_ai.settings_text(self.port, **kw))

    def wait_for_dialog(self, count, timeout=8):
        end = time.time() + timeout
        while len(g.SHOWN) < count and time.time() < end:
            g.run_timers()
            time.sleep(0.03)
        self.assertGreaterEqual(len(g.SHOWN), count, "expected a dialog; shown: %r" %
                                [d.title_text() for d in g.SHOWN])
        return g.SHOWN[-1]

    # ------------------------------------------------------------ menu
    def test_menu_on_other_sim_keeps_game_options(self):
        labels = g.menu_labels(g.ALEX, g.MIA)
        self.assertEqual(labels, ["Simulka AI > Talk...", "Simulka AI > Quick Chat...", "Simulka AI > Thoughts",
                                  "Simulka AI > Memory & Notes...", "Simulka AI > Notes"])
        affs = g.pie_menu(g.ALEX, g.MIA)
        self.assertIn(g.VanillaSocial, affs)  # the game's own options are still there

    def test_menu_on_self_has_notes_and_settings(self):
        self.assertEqual(g.menu_labels(g.ALEX, g.ALEX), ["Simulka AI > Thoughts", "Simulka AI > Memory & Notes...",
                                                         "Simulka AI > Notes", "Simulka AI > Settings..."])

    def test_notes_on_your_own_sim_and_shown_everywhere(self):
        ai.clear_notes("7", "world")
        ai.clear_notes("7", "1")
        g.click(g.ALEX, g.ALEX, "Simulka AI > Memory & Notes...")
        menu = g.SHOWN[-1]
        self.assertIn("What the AI knows about Alex.", menu.body_text())
        self.assertIn("No notes about Alex yet.", menu.body_text())
        self.assertEqual(menu.button_labels(), ["Add a note about Alex...", "Add a story note for this save...", "Close"])
        menu.press("Add a note about Alex...")
        g.SHOWN[-1].type_and_ok("dreams of opening a bakery")
        menu = g.SHOWN[-1]                     # the window comes back, showing the new note
        self.assertIn("Notes about Alex:\n- dreams of opening a bakery", menu.body_text())
        self.assertIn("Delete notes about Alex", menu.button_labels())
        # the same note is visible when Mia controls the household and clicks Alex
        g.click(g.MIA, g.ALEX, "Simulka AI > Memory & Notes...")
        self.assertIn("- dreams of opening a bakery", g.SHOWN[-1].body_text())
        self.assertIn("Undo the last exchange", g.SHOWN[-1].button_labels())
        g.SHOWN[-1].press("Delete notes about Alex")
        g.SHOWN[-1].ok()                        # confirm
        self.assertIn("No notes about Alex yet.", g.SHOWN[-1].body_text())
        self.assertEqual(ai.get_notes("7")["sims"].get("1"), None)

    # ------------------------------------------------------------ SIM-018
    def notification(self, dialog):
        from ui.ui_dialog_notification import UiDialogNotification
        self.assertIsInstance(dialog, UiDialogNotification)   # the blue window, top right
        return dialog.title_text(), dialog.body_text()

    def test_notes_shown_in_the_blue_window(self):
        """SIM-018: one click shows a Sim's notes on the notification wall, with their portrait."""
        ai.clear_notes("7", "world")
        ai.clear_notes("7", "2")
        ai.add_note("7", "2", "secretly loves jazz")
        ai.add_note("7", "2", "owes Alex 20 simoleons")
        ai.add_note("7", "world", "It always rains")
        before = len(g.SHOWN)
        g.click(g.ALEX, g.MIA, "Simulka AI > Notes")
        shown = g.SHOWN[before:]
        self.assertEqual(len(shown), 2)
        self.assertEqual(self.notification(shown[0]),
                         ("Notes about Mia", "Traits (the AI knows them):\nSnob and Hot-Headed\n\n"
                                             "- secretly loves jazz\n- owes Alex 20 simoleons"))
        self.assertEqual(shown[0].icon, ("icon", g.MIA.sim))   # Mia's portrait
        self.assertEqual(self.notification(shown[1]), ("Story notes for this save", "- It always rains"))
        ai.clear_notes("7", "world")
        ai.clear_notes("7", "2")

    def test_notes_window_when_there_are_none(self):
        ai.clear_notes("7", "world")
        ai.clear_notes("7", "1")
        before = len(g.SHOWN)
        g.click(g.ALEX, g.ALEX, "Simulka AI > Notes")      # works on your own Sim too
        shown = g.SHOWN[before:]
        self.assertEqual(len(shown), 1)
        title, text = self.notification(shown[0])
        self.assertEqual(title, "Notes about Alex")
        self.assertIn("No notes about Alex yet.", text)
        self.assertIn('"Simulka AI" > "Memory & Notes..."', text)

    def test_long_notes_are_split_over_several_messages(self):
        ai.clear_notes("7", "world")
        ai.clear_notes("7", "2")
        long_notes = ["note %d %s" % (i, "x" * 200) for i in range(9)]
        for text in long_notes:
            ai.add_note("7", "2", text)
        before = len(g.SHOWN)
        g.click(g.ALEX, g.MIA, "Simulka AI > Notes")
        shown = g.SHOWN[before:]
        self.assertGreater(len(shown), 1)
        titles = [d.title_text() for d in shown]
        self.assertEqual(titles[0], "Notes about Mia (1/%d)" % len(shown))
        self.assertTrue(shown[0].body_text().startswith("Traits (the AI knows them):\nSnob and Hot-Headed\n\n"))
        self.assertNotIn("Traits", shown[1].body_text())            # traits only in the first message
        joined = "\n".join(d.body_text() for d in shown).split("\n\n", 1)[1]
        self.assertEqual(joined, "\n".join("- " + x for x in ai.get_notes("7")["sims"]["2"]))  # nothing lost
        for d in shown:
            self.assertLessEqual(len(d.body_text()), 900)
        ai.clear_notes("7", "2")

    def test_notes_window_in_russian(self):
        settings.set_value("language", "Russian")
        ai.clear_notes("7", "world")
        ai.clear_notes("7", "2")
        ai.add_note("7", "2", "тайно любит джаз")
        self.assertIn("Симулька AI > Заметки", g.menu_labels(g.ALEX, g.MIA))
        before = len(g.SHOWN)
        g.click(g.ALEX, g.MIA, "Симулька AI > Заметки")
        self.assertEqual(self.notification(g.SHOWN[before]),
                         ("Заметки: Mia", "Черты характера (их знает ИИ):\nSnob and Hot-Headed\n\n- тайно любит джаз"))
        ai.clear_notes("7", "2")

    # ------------------------------------------------------------ SIM-030
    def test_traits_shown_with_the_notes(self):
        """SIM-030: the player sees the traits the mod reads, named the way the game names them."""
        ai.clear_notes("7", "world")
        ai.clear_notes("7", "2")
        g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
        body = g.SHOWN[-1].body_text()
        self.assertIn("What Alex and Mia remember about each other.\n\n"
                      "Traits (the AI knows them):\nSnob and Hot-Headed\n\nNo notes about Mia yet.", body)
        before = len(g.SHOWN)
        g.click(g.ALEX, g.MIA, "Simulka AI > Notes")
        title, text = self.notification(g.SHOWN[before])
        self.assertTrue(text.startswith("Traits (the AI knows them):\nSnob and Hot-Headed\n\nNo notes about Mia yet."))
        before = len(g.SHOWN)
        g.click(g.ALEX, g.ALEX, "Simulka AI > Notes")         # one trait
        self.assertIn("Traits (the AI knows them):\nGoofball\n", g.SHOWN[before].body_text())

    def test_traits_fall_back_to_plain_names(self):
        """If the game can't name a trait, the plain name from the mod is shown instead."""
        broken = g.trait("trait_Snob")
        broken.display_name = staticmethod(lambda sim_info: 1 / 0)
        old = g.MIA.trait_tracker.personality_traits
        g.MIA.trait_tracker.personality_traits = [broken]
        try:
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            self.assertIn("Traits (the AI knows them):\nSnob\n", g.SHOWN[-1].body_text())
        finally:
            g.MIA.trait_tracker.personality_traits = old

    def test_no_traits_no_traits_line(self):
        old = g.MIA.trait_tracker.personality_traits
        g.MIA.trait_tracker.personality_traits = []
        try:
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            self.assertNotIn("Traits", g.SHOWN[-1].body_text())
            self.assertIn("No notes about Mia yet.", g.SHOWN[-1].body_text())
        finally:
            g.MIA.trait_tracker.personality_traits = old

    # ------------------------------------------------------------ SIM-031
    def test_new_quick_chat_topics(self):
        """SIM-031: weather, interests, hobbies and dreams, each with its own instruction to the AI."""
        expected = {"Talk about the weather": "about the weather", "Discuss interests": "about their interests",
                    "Ask about hobbies": "about their hobbies", "Ask what they dream about": "what they dream about"}
        for label, phrase in expected.items():
            g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
            g.SHOWN[-1].press(label)
            self.wait_for_dialog(len(g.SHOWN) + 1)
            self.assertIn(phrase, fake_ai.CALLS[-1][1]["messages"][1]["content"])

    def test_new_quick_chat_topics_in_russian(self):
        settings.set_value("language", "Russian")
        g.click(g.ALEX, g.MIA, "Симулька AI > Быстрый разговор...")
        labels = g.SHOWN[-1].button_labels()
        for label in ["Поговорить о погоде", "Обсудить интересы", "Спросить про хобби", "Спросить, о чём мечтает"]:
            self.assertIn(label, labels)
        g.click(g.ALEX, g.MIA, "Симулька AI > Память и заметки...")
        self.assertIn("Черты характера (их знает ИИ):\nSnob and Hot-Headed", g.SHOWN[-1].body_text())

    # ------------------------------------------------------------ SIM-019
    def thought_window(self, before):
        end = time.time() + 8
        while time.time() < end:
            g.run_timers()
            news = [d for d in g.SHOWN[before:] if d.title_text().endswith(("thinks...", "думает..."))]
            if news:
                return news[-1]
            time.sleep(0.03)
        self.fail("no thought shown: %r" % [d.title_text() for d in g.SHOWN[before:]])

    def test_thought_from_the_menu(self):
        """SIM-019: the Sim's thought comes up in the top-right corner with their portrait."""
        ai.clear_notes("7", "2")
        ai.add_note("7", "2", "misses her mother")
        g.relate(g.MIA, g.LIN, [g.DAUGHTER], 80, bits_ba=[g.MOTHER])
        before = len(g.SHOWN)
        g.click(g.ALEX, g.MIA, "Simulka AI > Thoughts")
        shown = self.thought_window(before)
        self.assertIsInstance(shown, g.UiDialogNotification)
        self.assertEqual(shown.title_text(), "Mia Chen thinks...")
        self.assertEqual(shown.body_text(), "Thought from gemini: I should call Mom.")
        self.assertEqual(shown.icon[0], "icon")
        messages = fake_ai.CALLS[-1][1]["messages"]
        self.assertIn("inner thoughts", messages[0]["content"])
        self.assertIn("Write the thought in English", messages[0]["content"])
        for needle in ("Mia Chen", "Snob", "Lin Chen (family Daughter)", "misses her mother",
                       "Painter's Loft", "18:05"):
            self.assertIn(needle, messages[1]["content"])
        self.assertEqual(ai.get_thoughts("7", "2")[-1], "Thought from gemini: I should call Mom.")

        # the next one is asked not to repeat it, and a conversation with Mia knows what she thought
        g.click(g.ALEX, g.MIA, "Simulka AI > Thoughts")
        self.thought_window(len(g.SHOWN))
        self.assertIn("RECENT THOUGHTS (think something new, don't repeat them): Thought from gemini",
                      fake_ai.CALLS[-1][1]["messages"][1]["content"])
        g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
        g.SHOWN[-1].press("Tell a joke")
        self.wait_for_dialog(len(g.SHOWN) + 1)
        self.assertIn("WHAT YOU (Mia Chen) HAVE BEEN THINKING LATELY: Thought from gemini: I should call Mom.",
                      fake_ai.CALLS[-1][1]["messages"][1]["content"])

    def test_thought_follows_recent_conversation(self):
        ai.reset_pair("7", "1", "2")
        ai.put_pair("7", "1", "2", {"summary": "They planned a trip to the beach.",
                                    "log": [{"who": "Alex Rivera", "text": "Beach on Sunday?"}]})
        g.click(g.ALEX, g.MIA, "Simulka AI > Thoughts")
        self.thought_window(0)
        prompt = fake_ai.CALLS[-1][1]["messages"][1]["content"]
        self.assertIn("EARLIER: They planned a trip to the beach.", prompt)
        self.assertIn("Alex Rivera: Beach on Sunday?", prompt)

    def test_thought_on_your_own_sim_and_in_russian(self):
        settings.set_value("language", "Russian")
        g.click(g.ALEX, g.ALEX, "Симулька AI > Мысли")
        shown = self.thought_window(0)
        self.assertEqual(shown.title_text(), "Alex Rivera думает...")
        self.assertIn("Write the thought in Russian", fake_ai.CALLS[-1][1]["messages"][0]["content"])

    def test_thought_error_is_explained(self):
        fake_ai.BEHAVIOUR.update({"gemini": "500", "groq": "500", "ollama": "500"})
        g.click(g.ALEX, g.MIA, "Simulka AI > Thoughts")
        shown = self.wait_for_dialog(1)
        self.assertIn("Couldn't hear what Mia is thinking", shown.body_text())

    def test_no_thoughts_menu_on_babies_or_pets(self):
        g.MIA.age.name = "BABY"
        self.assertNotIn("Simulka AI > Thoughts", g.menu_labels(g.ALEX, g.MIA))
        self.assertNotIn("Simulka AI > Thoughts", g.menu_labels(g.ALEX, g.DOG))

    def test_thoughts_come_up_by_themselves(self):
        flows.auto_thought()                      # just loaded: too early
        g.run_timers()
        self.assertEqual(fake_ai.CALLS, [])
        flows._last_auto[0] = time.time() - 16 * 60   # "sometimes" = every 15 minutes
        flows.auto_thought()
        shown = self.thought_window(0)
        self.assertEqual(shown.title_text(), "Alex Rivera thinks...")   # the household's human on the lot
        calls = len(fake_ai.CALLS)
        flows.auto_thought()                      # and then not again right away
        self.assertEqual(len(fake_ai.CALLS), calls)

    def test_thoughts_by_themselves_runs_on_game_time_after_each_load(self):
        g.load_zone()
        timers = [a for a in g.ALARMS if a.active and a.cb.__name__ == "tick" and a.cb.__module__ == "simulka.game"]
        self.assertEqual(len(timers), 1)          # the one from the last load only
        flows._last_auto[0] = time.time() - 16 * 60
        timers[0].cb(timers[0])
        self.thought_window(0)

    def test_thoughts_by_themselves_can_be_off_or_often(self):
        g.click(g.ALEX, g.ALEX, "Simulka AI > Settings...")
        self.assertIn("Thoughts by themselves: Sometimes (about every 15 minutes)", g.SHOWN[-1].body_text())
        g.SHOWN[-1].press("Thoughts by themselves...")
        g.SHOWN[-1].press("Often (about every 6 minutes)")
        self.assertEqual(settings.load()["thoughts"], "often")
        self.assertIn("thoughts = often", open(settings.path(), encoding="utf-8").read())
        flows._last_auto[0] = time.time() - 7 * 60
        flows.auto_thought()
        self.thought_window(0)

        settings.set_value("thoughts", "off")
        del g.SHOWN[:], fake_ai.CALLS[:]
        flows._last_auto[0] = 0
        flows.auto_thought()
        g.run_timers()
        self.assertEqual(fake_ai.CALLS, [])

    def test_thoughts_by_themselves_fail_quietly(self):
        fake_ai.BEHAVIOUR.update({"gemini": "500", "groq": "500", "ollama": "500"})
        flows._last_auto[0] = 0
        flows.auto_thought()
        end = time.time() + 8
        while game.worker.has_pending() and time.time() < end:
            g.run_timers()
            time.sleep(0.03)
        g.run_timers()
        self.assertEqual(g.SHOWN, [])             # no error window popping up during play
        self.assertIn("thought failed", open(os.path.join(core.data_dir(), "errors.log"), encoding="utf-8").read())

    # ------------------------------------------------------------ SIM-007 / SIM-034 bubbles
    def bubbles(self, name=None):
        return [str(b.category_icon.name) for who, b in g.BALLOONS if name in (None, who)]

    def log(self):
        with open(os.path.join(core.data_dir(), "errors.log"), encoding="utf-8") as fh:
            return fh.read()

    def test_reply_also_shows_speech_bubbles(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
        g.SHOWN[-1].press("Tell a joke")
        self.wait_for_dialog(len(g.SHOWN) + 1)
        self.assertEqual(self.bubbles("Alex"), ["[SIMULKA:S#A64CC8@7]Why did the chicken cross the road?"])
        self.assertEqual(self.bubbles("Mia"), ["[SIMULKA:S#A64CC8@7]Reply from gemini"])
        self.assertEqual((g.BALLOONS[0][1].type, g.BALLOONS[0][1].duration), (1, game.BUBBLE_DURATION))
        self.assertTrue(any(d.title_text() == "Mia Chen" for d in g.SHOWN))   # the wall still has it

    def test_bubble_frame_has_the_colour_of_the_emotion(self):
        """SIM-036: purple for Playful; a plain frame for Fine, unknown moods and thoughts."""
        def mood(name):
            return mock.patch.object(type(g.MIA), "get_mood", lambda self: type(name, (), {}))
        for name, marker in (("Mood_Playful", "S#A64CC8"), ("Mood_Angry", "S#D9372B"),
                             ("Mood_Fine", "S"), ("Mood_FromSomeNewPack", "S")):
            with mood(name):
                game.show_bubble(g.MIA, "Hi!")
            self.assertEqual(self.bubbles()[-1], "[SIMULKA:%s@7]Hi!" % marker)
        game.show_bubble(g.MIA, "Hi!", "thought")
        self.assertEqual(self.bubbles()[-1], "[SIMULKA:T@7]Hi!")
        for color in game.MOOD_COLORS.values():
            self.assertRegex(color, "^[0-9A-F]{6}$")            # the movie reads exactly 6 hex digits

    def test_bubble_confirmed_by_the_movie(self):
        fell_back = []
        self.assertTrue(game.show_bubble(g.MIA, "Hi!", fallback=lambda: fell_back.append(1)))
        g.COMMANDS["simulka.ui_hello"]("loaded", _connection=1)                # what the movie sends
        g.COMMANDS["simulka.bubble_ack"](str(g.MIA.sim_id), _connection=1)
        g.run_timers()
        self.assertEqual((fell_back, game._bubbles, game._bubble_misses), ([], {}, [0]))
        self.assertIn("the game's interface confirmed one", self.log())

    def test_bubble_waits_for_its_timer_then_falls_back(self):
        """Build 15 gave up on every bubble at once: the game refused its timer."""
        fell_back = []
        game.show_bubble(g.MIA, "Hi!", "thought", fallback=lambda: fell_back.append(1))
        gc.collect()
        self.assertEqual((self.bubbles(), fell_back), (["[SIMULKA:T@7]Hi!"], []))
        self.assertNotIn("bubble timer failed", self.log())
        g.run_timers()
        self.assertEqual((fell_back, game._bubbles), ([1], {}))
        end = time.time() + 5
        while "bubbles check:" not in self.log() and time.time() < end:
            time.sleep(0.02)
        self.assertIn("bubbles check: our package: NOT FOUND", self.log())

    def test_no_empty_balloons_when_the_movie_never_answers(self):
        for _ in range(4):
            game.show_bubble(g.MIA, "Hi!")
            g.run_timers()
        self.assertEqual(len(g.BALLOONS), 2)
        game.show_bubble(g.MIA, "Hi!", force=True)              # the test command still tries
        self.assertEqual(len(g.BALLOONS), 3)
        g.COMMANDS["simulka.ui_hello"]("loaded", _connection=1)
        game.show_bubble(g.MIA, "Hi!")
        self.assertEqual(len(g.BALLOONS), 4)

    def test_missed_bubbles_dont_switch_them_off_once_the_movie_answered(self):
        """Build 19: two bubbles in a row on Sims out of view, and no more until the game restarted."""
        g.COMMANDS["simulka.ui_hello"]("loaded", _connection=1)
        for _ in range(5):
            game.show_bubble(g.MIA, "Hi!")
            g.run_timers()
            g.run_timers()
        self.assertEqual(len(g.BALLOONS), 10)                   # each one is also sent once more

    def test_lost_bubble_is_sent_once_more(self):
        """Build 20's log: now and then a bubble "arrived, but without its text"."""
        fell_back = []
        g.COMMANDS["simulka.ui_hello"]("loaded", _connection=1)
        game.show_bubble(g.MIA, "Hi!", fallback=lambda: fell_back.append(1))
        g.COMMANDS["simulka.ui_hello"]("notext", str(g.MIA.sim_id), _connection=1)
        self.assertEqual(len(g.BALLOONS), 2)
        g.COMMANDS["simulka.ui_hello"]("notext", str(g.MIA.sim_id), _connection=1)
        g.run_timers()
        self.assertEqual((len(g.BALLOONS), fell_back), (2, [1]))
        game.show_bubble(g.MIA, "Hi!", fallback=lambda: fell_back.append(2))
        g.run_timers()                                          # no answer: sent again
        g.COMMANDS["simulka.bubble_ack"](str(g.MIA.sim_id), _connection=1)
        g.run_timers()
        self.assertEqual((len(g.BALLOONS), fell_back), (4, [1]))

    def test_bubble_time_setting(self):
        """SIM-035: how long bubbles stay is chosen in the settings."""
        g.click(g.ALEX, g.ALEX, "Simulka AI > Settings...")
        self.assertIn("Bubbles stay: 7 s", g.SHOWN[-1].body_text())
        g.SHOWN[-1].press("How long bubbles stay...")
        self.assertEqual(g.SHOWN[-1].button_labels()[0], "5 seconds")
        g.SHOWN[-1].press("15 seconds")
        self.assertEqual(g.SHOWN[-1].body_text(), "Bubbles stay for 15 seconds.")
        game.show_bubble(g.MIA, "Hi!", "thought")
        self.assertEqual(self.bubbles(), ["[SIMULKA:T@15]Hi!"])
        for typed, used in (("2,5", 3), ("900", 60), ("abc", 7), ("", 7), ("nan", 7), ("inf", 7)):
            settings.set_value("bubble_seconds", typed)
            self.assertEqual(game.bubble_seconds(), used, typed)

    def test_newer_bubble_on_the_same_sim(self):
        fell_back = []
        for text in ("one", "two"):
            game.show_bubble(g.MIA, text, fallback=lambda text=text: fell_back.append(text))
        g.run_timers()
        self.assertEqual((fell_back, game._bubble_misses), (["two"], [1]))

    def test_no_bubble_for_sims_not_here_or_long_text_cut(self):
        fell_back = []
        away = g.FakeSimInfo(77, "Nora", "Far", [])
        away.sim = None
        self.assertFalse(game.show_bubble(away, "Hi!", fallback=lambda: fell_back.append(1)))
        self.assertEqual((fell_back, g.BALLOONS), ([1], []))
        game.show_bubble(g.MIA, "word " * 100)
        text = self.bubbles()[-1]
        self.assertTrue(text.endswith("\u2026") and len(text) == len("[SIMULKA:S#A64CC8@7]") + game.BUBBLE_MAX_CHARS)

    def test_thought_also_in_a_cloud(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Thoughts")
        self.thought_window(0)
        self.assertEqual(self.bubbles("Mia"), ["[SIMULKA:T@7]Thought from gemini: I should call Mom."])
        self.assertEqual(g.BALLOONS[-1][1].type, 0)

    def test_phone_reply_has_no_bubbles(self):
        flows.show_bubbles(g.ALEX, g.MIA, {"actor_line": "Hi", "reply": "Hey"}, nearby=False)
        self.assertEqual(g.BALLOONS, [])

    def test_bubble_test_command(self):
        g.COMMANDS["simulka.bubbletest"]("thought", "Pizza?", _connection=1)
        self.assertEqual(self.bubbles("Alex"), ["[SIMULKA:T@7]Pizza?"])
        g.run_timers()
        self.assertIn("no bubble", " ".join(g.OUTPUT))

    # ------------------------------------------------------------ SIM-033
    def quick_topics(self, actor, target):
        g.click(actor, target, "Simulka AI > Quick Chat...")
        return g.SHOWN[-1].button_labels()

    def test_no_flirting_with_family(self):
        """SIM-033: a mother and daughter don't get "Flirt"; everyone else still does."""
        g.relate(g.LIN, g.MIA, [g.MOTHER], 80, bits_ba=[g.DAUGHTER])
        g.relate(g.BELLA, g.MIA, [g.DAUGHTER], 70, bits_ba=[g.MOTHER])
        self.assertNotIn("Flirt", self.quick_topics(g.BELLA, g.MIA))
        self.assertNotIn("Flirt", self.quick_topics(g.MIA, g.BELLA))
        labels = self.quick_topics(g.ALEX, g.MIA)
        self.assertIn("Flirt", labels)
        self.assertIn("Tell a joke", labels)

    def test_family_found_by_labels_when_the_game_check_is_missing(self):
        g.relate(g.BELLA, g.MIA, [g.DAUGHTER], 70, bits_ba=[g.MOTHER])
        test = g.FakeSimInfo.incest_prevention_test
        del g.FakeSimInfo.incest_prevention_test
        try:
            self.assertNotIn("Flirt", self.quick_topics(g.BELLA, g.MIA))
        finally:
            g.FakeSimInfo.incest_prevention_test = test

    def test_no_flirting_with_children_or_between_teen_and_adult(self):
        g.MIA.age.name = "CHILD"
        self.assertNotIn("Flirt", self.quick_topics(g.ALEX, g.MIA))
        g.MIA.age.name = "TEEN"
        self.assertNotIn("Flirt", self.quick_topics(g.ALEX, g.MIA))
        g.ALEX.age.name = "TEEN"
        self.assertIn("Flirt", self.quick_topics(g.ALEX, g.MIA))   # two teens: the game allows it

    # ------------------------------------------------------------ SIM-055
    FLIRTY = 'say:{"actor_line": "A line", "reply": "An answer", "thought": "A thought", "mood": "flirty", "action": "kiss"}'
    EVER = ("Never write romance involving children younger than teens, between relatives, or between a teen and "
            "an adult. Never write anything sexual about a child or a teen. Both rules always hold, also when "
            "talking or thinking about other people. ")
    HERE = "Nothing romantic, flirty or sexual is allowed between"

    def pair(self, alex="ADULT", mia="ADULT", related=False):
        """Alex and Mia with these ages, family or not; put back after the test."""
        for sim in (g.ALEX, g.MIA):
            self.addCleanup(setattr, sim, "age", sim.age)
        old = dict(g.RELATIONS)
        self.addCleanup(lambda: (g.RELATIONS.clear(), g.RELATIONS.update(old)))
        g.ALEX.age, g.MIA.age = (g.types.SimpleNamespace(name=a) for a in (alex, mia))
        g.relate(g.ALEX, g.MIA, [g.MOTHER if related else g.ACQUAINTANCE], 60)
        ai.reset_pair("7", "1", "2")
        del g.SHOWN[:], g.OUTPUT[:], fake_ai.CALLS[:]

    def answer(self, count):
        """Waits for the answer: (rules in the prompt, the rest of the prompt, the answer shown)."""
        shown = self.wait_for_dialog(count)
        system, user = [m["content"] for m in fake_ai.CALLS[-1][1]["messages"]]
        return system, user, shown.body_text()

    NOT_ALLOWED = [dict(related=True), dict(mia="CHILD"), dict(alex="CHILD", mia="CHILD"), dict(mia="TEEN"),
                   dict(alex="TEEN"), dict(mia="INFANT"), dict(mia=""), dict(mia=None), dict(alex="SOMETHING_NEW")]
    ALLOWED = [dict(), dict(alex="TEEN", mia="TEEN"), dict(alex="YOUNGADULT", mia="ELDER")]

    def test_flirt_command_checks_who_the_sims_are(self):
        for who in self.NOT_ALLOWED:
            for words in ((), ("a", "line")):
                with self.subTest(who=who, words=words):
                    self.pair(**who)
                    g.COMMANDS["chat.flirt"]("Mia", *words, _connection=1)
                    self.assertFalse(game.worker.has_pending())
                    self.assertEqual(fake_ai.CALLS, [])
                    self.assertEqual([self.notification(d) for d in g.SHOWN], [
                        ("Simulka AI", "Alex and Mia can't flirt. Flirting isn't possible between relatives, "
                                       "with children, or between a teen and an adult.")])
                    self.assertEqual(g.OUTPUT, [])
        settings.set_value("language", "Russian")
        g.COMMANDS["chat.flirt"]("Mia", _connection=1)
        self.assertIn("Alex и Mia не могут флиртовать.", g.SHOWN[-1].body_text())

    def test_flirt_command_for_everyone_else(self):
        for who in self.ALLOWED:
            with self.subTest(who=who):
                self.pair(**who)
                g.COMMANDS["chat.flirt"]("Mia", _connection=1)
                self.assertIn("Mia is thinking", " ".join(g.OUTPUT))
                self.assertIn("NOW: Alex Rivera flirts with Mia Chen.", self.answer(2)[1])

    def test_quick_chat_checks_again_when_flirt_is_picked(self):
        self.pair()
        g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
        menu = g.SHOWN[-1]
        g.MIA.age.name = "CHILD"
        menu.press("Flirt")
        self.assertIn("can't flirt", g.SHOWN[-1].body_text())
        self.assertFalse(game.worker.has_pending())
        self.assertEqual(fake_ai.CALLS, [])

    def talk(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Talk...")
        g.SHOWN[-1].type_and_ok("A line")
        return self.answer(3)

    def text(self):
        g.tap(g.ALEX, "phone_Social", self.TEXT)
        g.SHOWN[-1].pick(g.MIA)
        g.SHOWN[-1].type_and_ok("A line")
        return self.answer(4)

    def console(self):
        g.COMMANDS["chat"]("Mia", "A", "line", _connection=1)
        return self.answer(2)

    def test_ai_is_told_when_romance_is_not_allowed(self):
        fake_ai.BEHAVIOUR["gemini"] = self.FLIRTY
        for who in self.NOT_ALLOWED:
            for way in (self.talk, self.text, self.console):
                if way == self.text and who.get("mia") == "INFANT":
                    continue                      # has no phone
                with self.subTest(who=who, way=way.__name__):
                    self.pair(**who)
                    system, user, shown = way()
                    self.assertIn(self.EVER, system)
                    self.assertIn(self.HERE + " Alex Rivera and Mia Chen", system)
                    self.assertNotIn("flirty,", system.split("JSON object")[1])
                    self.assertNotIn("kiss", system)
                    self.assertIn('says to you: "A line"', user)
                    self.assertEqual(shown, "An answer")          # no gesture
                    self.assertEqual(ai.get_pair("7", "1", "2")["log"][-1]["mood"], "fine")

    def test_nothing_changes_when_romance_is_allowed(self):
        fake_ai.BEHAVIOUR["gemini"] = self.FLIRTY
        for who in self.ALLOWED:
            with self.subTest(who=who):
                self.pair(**who)
                system, _, shown = self.talk()
                self.assertIn(self.EVER, system)
                self.assertNotIn(self.HERE, system)
                self.assertIn("one of: " + ", ".join(ai.MOODS) + ",", system)
                self.assertIn("one of: " + ", ".join(ai.ACTIONS) + " ", system)
                self.assertEqual(shown, "An answer\n(Mia wants to kiss)")
                self.assertEqual(ai.get_pair("7", "1", "2")["log"][-1]["mood"], "flirty")

    def test_every_topic_and_command_carries_the_rules(self):
        """Each Quick Chat topic and each chat.<topic> command, for allowed and other pairs."""
        for who, allowed in ((dict(alex="TEEN", mia="TEEN"), True), (dict(), True),
                             (dict(related=True), False), (dict(mia="CHILD"), False)):
            for style in flows.STYLES:
                if style == "flirt" and not allowed:
                    continue                      # never sent: tested above
                for way in ("menu", "console"):
                    with self.subTest(who=who, style=style, way=way):
                        self.pair(**who)
                        if way == "menu":
                            g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
                            g.SHOWN[-1].press(flows.t("style_" + style))
                            system, user, _ = self.answer(3)
                        else:
                            g.COMMANDS["chat." + style]("Mia", _connection=1)
                            system, user, _ = self.answer(2)
                        self.assertEqual(system.count(self.EVER), 1)
                        self.assertEqual(self.HERE in system, not allowed)
                        self.assertIn("NOW: " + ai.STYLE_PROMPTS[style].format(
                            actor="Alex Rivera", target="Mia Chen"), user)

    def test_two_teens_may_flirt_but_nothing_sexual_is_written(self):
        self.pair(alex="TEEN", mia="TEEN")
        prompts = [self.talk()[0]]
        del g.SHOWN[:]
        g.click(g.ALEX, g.MIA, "Simulka AI > Thoughts")
        self.thought_window(0)
        prompts.append(fake_ai.CALLS[-1][1]["messages"][0]["content"])
        self.assertIn("inner thoughts", prompts[1])
        for system in prompts:
            self.assertIn("Never write anything sexual about a child or a teen.", system)
            self.assertIn(self.EVER, system)
            self.assertNotIn(self.HERE, system)
            self.assertIn("flirty", system)

    def test_family_check_that_fails_means_no_romance(self):
        def broken(*args, **kwargs):
            raise RuntimeError("changed by a game update")
        service = g.FakeRelService
        test = g.FakeSimInfo.incest_prevention_test
        for part in ("the game's check", "the labels"):
            with self.subTest(part=part):
                self.pair()
                game._romance_noted.clear()
                before = self.log().count("family check failed")
                with mock.patch.object(g.FakeSimInfo, "incest_prevention_test", broken):
                    if part == "the labels":
                        del g.FakeSimInfo.incest_prevention_test
                    with mock.patch.object(service, "get_all_bits", broken):
                        self.assertNotIn("Flirt", self.quick_topics(g.ALEX, g.MIA))
                        del g.SHOWN[:]
                        system, _, shown = self.talk()
                self.assertIs(g.FakeSimInfo.incest_prevention_test, test)
                self.assertIn(self.HERE, system)
                self.assertIn("Reply from gemini", shown)
                self.assertEqual(self.log().count("family check failed"), before + 1)

    def test_thoughts_of_the_young_are_never_flirty(self):
        fake_ai.BEHAVIOUR["gemini"] = self.FLIRTY
        for age, allowed in (("TODDLER", False), ("CHILD", False), ("", False), ("TEEN", True), ("ADULT", True)):
            with self.subTest(age=age):
                self.pair(mia=age)
                answers = []
                think = ai.think
                with mock.patch.object(ai, "think", lambda req: answers.append(think(req)) or answers[-1]):
                    g.click(g.ALEX, g.MIA, "Simulka AI > Thoughts")
                    self.assertEqual(self.thought_window(0).body_text(), "A thought")
                system = fake_ai.CALLS[-1][1]["messages"][0]["content"]
                self.assertIn(self.EVER, system)
                self.assertEqual("flirty" in system, allowed)
                self.assertEqual(answers[0]["mood"], "flirty" if allowed else "fine")

    def test_married_couple_loses_nothing(self):
        fake_ai.BEHAVIOUR["gemini"] = self.FLIRTY
        self.pair(alex="ADULT", mia="ELDER")
        g.relate(g.ALEX, g.MIA, [g.SPOUSE], 90)
        self.assertIn("Flirt", self.quick_topics(g.ALEX, g.MIA))
        del g.SHOWN[:]
        system, user, shown = self.talk()
        self.assertNotIn(self.HERE, system)
        self.assertIn("Married", user)
        self.assertEqual(shown, "An answer\n(Mia wants to kiss)")

    def test_writing_back_by_phone_checks_again(self):
        """The Reply... button on a text message works out the rule for each message."""
        self.pair()
        system, _, _ = self.text()
        self.assertNotIn(self.HERE, system)
        g.MIA.age.name = "TEEN"
        g.SHOWN[-1].press("Reply...")
        g.SHOWN[-1].type_and_ok("Another line")
        system, user, _ = self.answer(7)
        self.assertIn('says to you: "Another line"', user)
        self.assertIn(self.HERE + " Alex Rivera and Mia Chen", system)

    def test_age_that_raises_means_no_romance_but_talking_works(self):
        class NoAge:
            @property
            def name(self):
                raise RuntimeError("changed by a game update")
        fake_ai.BEHAVIOUR["gemini"] = self.FLIRTY
        self.pair()
        with mock.patch.object(g.MIA, "age", NoAge()):
            g.COMMANDS["chat.flirt"]("Mia", _connection=1)
            self.assertIn("can't flirt", g.SHOWN[-1].body_text())
            self.assertEqual(fake_ai.CALLS, [])
            self.assertNotIn("Flirt", self.quick_topics(g.ALEX, g.MIA))
            del g.SHOWN[:]
            system, _, shown = self.talk()
            self.assertIn(self.HERE, system)
            self.assertEqual(shown, "An answer")

    def test_any_new_way_to_flirt_is_stopped_in_send(self):
        self.pair(related=True)
        done = []
        self.assertFalse(flows.send(g.ALEX, g.MIA, "flirt", "", nearby=False, on_done=done.append))
        self.assertFalse(game.worker.has_pending())
        self.assertEqual((done, fake_ai.CALLS, len(g.SHOWN)), ([], [], 1))

    def test_thoughts_that_come_by_themselves_know_the_rule(self):
        self.pair(alex="CHILD")
        flows._last_auto[0] = time.time() - 16 * 60
        flows.auto_thought()
        self.assertEqual(self.thought_window(0).title_text(), "Alex Rivera thinks...")
        system = fake_ai.CALLS[-1][1]["messages"][0]["content"]
        self.assertIn(self.EVER, system)
        self.assertNotIn("flirty", system)

    # ------------------------------------------------------------ SIM-032
    def mias_people(self):
        g.relate(g.MIA, g.LIN, [g.DAUGHTER], 80, bits_ba=[g.MOTHER])
        g.relate(g.MIA, g.BELLA, [g.ENEMY], -65)
        g.relate(g.MIA, g.DOG, [g.ACQUAINTANCE], 10)     # barely knows: left out

    def test_family_and_close_people_shown_to_the_player(self):
        self.mias_people()
        ai.clear_notes("7", "2")
        g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
        body = g.SHOWN[-1].body_text()
        self.assertIn("Traits (the AI knows them):\nSnob and Hot-Headed\n\n"
                      "Family and close people (the AI knows them):\nLin Chen: Daughter\nBella Goth: Enemy\n\n"
                      "No notes about Mia yet.", body)
        self.assertNotIn("Rex", body)
        before = len(g.SHOWN)
        g.click(g.ALEX, g.MIA, "Simulka AI > Notes")
        self.assertIn("Family and close people (the AI knows them):\nLin Chen: Daughter\nBella Goth: Enemy",
                      g.SHOWN[before].body_text())

    def test_family_and_close_people_go_to_the_ai(self):
        self.mias_people()
        g.relate(g.ALEX, g.BELLA, [g.SPOUSE], 90)
        g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
        g.SHOWN[-1].press("Gossip")
        self.wait_for_dialog(len(g.SHOWN) + 1)
        prompt = fake_ai.CALLS[-1][1]["messages"][1]["content"]
        self.assertIn("family and close people: Lin Chen (family Daughter); Bella Goth (Enemy)", prompt)
        self.assertIn("family and close people: Bella Goth (Married)", prompt)

    def test_people_list_is_kept_short_family_first(self):
        extra = [g.FakeSimInfo(100 + i, "Friend%d" % i, "Smith", []) for i in range(12)]
        g.EVERYONE.extend(extra)
        try:
            for i, f in enumerate(extra):
                g.relate(g.MIA, f, [g.GOOD_FRIENDS], 50 + i)
            g.relate(g.MIA, g.LIN, [g.DAUGHTER], 45, bits_ba=[g.MOTHER])
            from simulka import game
            people = game.connections(g.MIA)
            self.assertEqual(len(people), game.MAX_CONNECTIONS)
            self.assertEqual(people[0]["name"], "Lin Chen")          # family first
            self.assertEqual(people[1]["name"], "Friend11 Smith")    # then the closest
        finally:
            for f in extra:
                g.EVERYONE.remove(f)

    def test_family_in_russian(self):
        settings.set_value("language", "Russian")
        self.mias_people()
        g.click(g.ALEX, g.MIA, "Симулька AI > Память и заметки...")
        self.assertIn("Семья и близкие люди (их знает ИИ):\nLin Chen: Daughter", g.SHOWN[-1].body_text())

    def test_not_offered_to_autonomy_or_pets_or_objects(self):
        self.assertEqual(g.menu_labels(g.ALEX, g.MIA, source=g.InteractionSource.AUTONOMY), [])
        self.assertEqual(g.menu_labels(g.ALEX, g.DOG), [])
        chair = g.GameObject()
        self.assertEqual([a for a in chair.super_affordances() if hasattr(a, "get_name")], [])

    def test_install_is_idempotent_and_class_level_call_works(self):
        before = g.ScriptObject.__dict__["super_affordances"]
        self.assertTrue(interactions.install())
        self.assertIs(g.ScriptObject.__dict__["super_affordances"], before)
        self.assertEqual(tuple(g.Sim.super_affordances()), (g.VanillaSocial,))  # no instance: unchanged

    def test_interactions_meet_game_requirements(self):
        guids = set()
        for cls in interactions._classes:
            self.assertFalse(cls.INSTANCE_SUBCLASSES_ONLY)
            self.assertTrue(cls.immediate)
            self.assertFalse(cls.allow_autonomous)
            guids.add(cls.guid64)
        self.assertEqual(len(guids), len(interactions._classes))

    def test_menu_in_russian(self):
        settings.set_value("language", "Russian")
        self.assertIn("Симулька AI > Сказать...", g.menu_labels(g.ALEX, g.MIA))

    # ------------------------------------------------------------ SIM-057: the "Simulka AI" group
    ON_OTHERS = ["Talk...", "Quick Chat...", "Thoughts", "Memory & Notes...", "Notes"]
    ON_YOURSELF = ["Thoughts", "Memory & Notes...", "Notes", "Settings..."]
    ON_OTHERS_RU = ["Сказать...", "Быстрый разговор...", "Мысли", "Память и заметки...", "Заметки"]
    ON_YOURSELF_RU = ["Мысли", "Память и заметки...", "Заметки", "Настройки..."]

    def seen(self, target):
        return {group: list(options) for group, options in g.menu(g.ALEX, target).items()}

    def test_one_group_whatever_language_the_game_runs_in(self):
        for locale in menu_package.LOCALES:
            g.start_game(*MENU_PACKAGES, locale=locale)
            for language, name, others, yourself in (
                    ("English", "Simulka AI", self.ON_OTHERS, self.ON_YOURSELF),
                    ("Russian", "Симулька AI", self.ON_OTHERS_RU, self.ON_YOURSELF_RU)):
                settings.set_value("language", language)       # changed while playing
                self.assertEqual(self.seen(g.MIA), {name: others})
                self.assertEqual(self.seen(g.ALEX), {name: yourself})

    def test_the_same_sims_get_the_same_options_in_the_group(self):
        self.assertEqual(self.seen(g.DOG), {})
        for age, options in (("CHILD", self.ON_OTHERS), ("INFANT", [o for o in self.ON_OTHERS if o != "Thoughts"])):
            with mock.patch.object(g.MIA.age, "name", age):
                self.assertEqual(self.seen(g.MIA), {"Simulka AI": options})
                g.start_game()
                self.assertEqual(self.seen(g.MIA), {None: ["Simulka AI: " + o for o in options]})
                g.start_game(*MENU_PACKAGES)

    def test_without_the_group_the_menu_is_as_before(self):
        before = self.log().count("no Simulka AI group")
        g.start_game()                                          # the .package wasn't copied
        for _ in range(3):
            self.assertEqual(self.seen(g.MIA), {None: ["Simulka AI: " + o for o in self.ON_OTHERS]})
        settings.set_value("language", "Russian")
        self.assertEqual(self.seen(g.ALEX), {None: ["Симулька AI: " + o for o in self.ON_YOURSELF_RU]})
        g.click(g.ALEX, g.MIA, "Симулька AI: Заметки")
        self.assertEqual(len(g.SHOWN), 1)
        self.assertEqual(self.log().count("no Simulka AI group"), before + 1)

    def test_an_error_while_looking_for_the_group(self):
        import services
        before = self.log().count("no Simulka AI group")
        with mock.patch.object(services, "get_instance_manager", side_effect=KeyError("new patch")):
            self.assertEqual(self.seen(g.MIA), {None: ["Simulka AI: " + o for o in self.ON_OTHERS]})
        self.assertEqual(self.log().count("no Simulka AI group"), before + 1)

    def test_playing_a_pet_only_settings_are_in_the_group(self):
        self.assertEqual({group: list(o) for group, o in g.menu(g.DOG, g.DOG).items()}, {"Simulka AI": ["Settings..."]})
        self.assertEqual(g.menu(g.DOG, g.MIA), {})

    def test_the_group_loaded_later_is_used(self):
        """Asked before the game has its categories, the mod must not remember the "no"."""
        g.start_game()
        self.assertEqual(list(self.seen(g.MIA)), [None])
        g.start_game(*MENU_PACKAGES)
        self.assertEqual(self.seen(g.MIA), {"Simulka AI": self.ON_OTHERS})

    def test_only_one_of_the_groups_loaded(self):
        """The other language then has its options one by one, never in a group with the wrong name."""
        del g.CATEGORIES[interactions.GROUPS["ru"]]
        self.assertEqual(self.seen(g.MIA), {"Simulka AI": self.ON_OTHERS})
        settings.set_value("language", "Russian")
        self.assertEqual(self.seen(g.MIA), {None: ["Симулька AI: " + o for o in self.ON_OTHERS_RU]})

    def test_the_name_of_a_running_option(self):
        """sims/ui_manager.py asks the interaction itself for its name, with no arguments."""
        option = g.menu(g.ALEX, g.MIA)["Simulka AI"]["Thoughts"]
        self.assertEqual(option(g.ALEX.sim, g.MIA.sim).get_name(), "Thoughts")

    def test_the_group_when_the_settings_cant_be_read(self):
        settings.set_value("language", "Russian")
        self.assertEqual(list(self.seen(g.MIA)), ["Симулька AI"])
        with mock.patch.object(settings, "_read", side_effect=PermissionError("held")):
            self.assertEqual(self.seen(g.MIA), {"Симулька AI": self.ON_OTHERS_RU})

    def test_guides_name_every_file_and_the_new_menu(self):
        for guide, name, talk in (("INSTALL_EN.md", "Simulka AI", "Talk"), ("INSTALL_RU.md", "Симулька AI", "Сказать")):
            with open(os.path.join(ROOT, "docs", guide), encoding="utf-8") as fh:
                text = fh.read()
            for wanted in ("Simulka.ts4script", "Simulka_Menu.package", "Simulka_UI.package", "| **%s…** |" % talk):
                self.assertIn(wanted, text)
            self.assertNotIn("\n| **%s: %s…** |" % (name, talk), text)    # its row in the table of options

    def test_the_group_doesnt_touch_the_phone(self):
        with_group = {app: list(options) for app, options in g.phone(g.ALEX).items()}
        self.assertIn(self.TEXT, with_group["phone_Social"])
        g.start_game()
        self.assertEqual({app: list(options) for app, options in g.phone(g.ALEX).items()}, with_group)

    # ------------------------------------------------------------ SIM-020: the phone
    TEXT = "Simulka AI: Text a Sim..."

    def know(self, *pairs):
        saved = dict(g.RELATIONS)
        self.addCleanup(lambda: (g.RELATIONS.clear(), g.RELATIONS.update(saved)))
        g.RELATIONS.clear()
        for other, bits, score in pairs:
            g.relate(g.ALEX, other, bits, score)

    def test_phone_option_sits_with_the_games_chats(self):
        apps = g.phone(g.ALEX)
        self.assertEqual(list(apps["phone_Social"]), ["phone_Chat", "phone_InviteOver", self.TEXT])
        self.assertEqual(len(apps["phone_Travel"]), 3)          # the game's own options are all there
        self.assertEqual(len(apps["phone_Social_Folder"]), 3)
        self.assertNotIn(self.TEXT, g.menu_labels(g.ALEX, g.ALEX) + g.menu_labels(g.ALEX, g.MIA))
        interactions.install_phone()                            # every loading screen does this
        self.assertEqual(len(g.phone(g.ALEX)["phone_Social"]), 3)
        self.assertNotIn(interactions._phone_class[0].guid64, [c.guid64 for c in interactions._classes])

    def test_phone_keeps_working_when_no_app_fits(self):
        with mock.patch.object(g.Sim, "_phone_affordances", [g.phone_option("phone_Loose", None)]):
            self.assertEqual(g.phone(g.ALEX), {})
        with mock.patch.object(interactions, "phone_category", side_effect=RuntimeError("boom")):
            self.assertEqual(len(g.phone(g.ALEX)["phone_Social"]), 2)

    def test_phone_text_conversation(self):
        self.know((g.LIN, [g.ACQUAINTANCE], 5))      # not on this lot
        g.tap(g.ALEX, "phone_Social", self.TEXT)
        g.SHOWN[-1].pick(g.LIN)
        box = g.SHOWN[-1]
        self.assertEqual((box.title_text(), box.body_text()),
                         ("Text message: Alex to Lin", "What does Alex write to Lin?"))
        box.type_and_ok("Are you home?")
        self.wait_for_dialog(4)
        sent, answer = g.SHOWN[2], g.SHOWN[3]
        self.assertEqual(self.notification(sent), ("Alex Rivera (text message)", "Are you home?"))
        # the answer has no gesture: they aren't together
        self.assertEqual(self.notification(answer), ("Lin Chen (text message)", "Reply from gemini"))
        self.assertEqual(answer.button_labels(), ["Reply..."])
        self.assertEqual(int(answer.expand_behavior), 1)          # or the game hides the button
        self.assertIs(answer.owner, g.ALEX)
        self.assertIs(answer.icon[1], g.LIN.get_sim_instance())
        self.assertEqual(g.BALLOONS, [])
        self.assertIn("texting each other by phone", fake_ai.CALLS[-1][1]["messages"][1]["content"])
        answer.press("Reply...")
        g.SHOWN[-1].type_and_ok("Coming over!")
        self.wait_for_dialog(7)
        self.assertIn("Are you home?", fake_ai.CALLS[-1][1]["messages"][1]["content"])   # remembered
        self.assertEqual(g.SHOWN[-1].button_labels(), ["Reply..."])

    def test_closing_a_text_message_or_the_contacts_does_nothing(self):
        self.know((g.LIN, [g.ACQUAINTANCE], 5))
        g.tap(g.ALEX, "phone_Social", self.TEXT)
        g.SHOWN[-1].cancel()
        self.assertEqual(len(g.SHOWN), 1)
        flows.show_text(g.ALEX, g.LIN, {"ok": True, "reply": "Hey"})
        g.SHOWN[-1].respond(-1)
        self.assertEqual(len(g.SHOWN), 2)

    def test_phone_contacts(self):
        baby = g.FakeSimInfo(6, "Tom", "Chen", [])
        baby.age.name = "INFANT"
        ghost = g.FakeSimInfo(7, "Olive", "Specter", [], household_id=50)
        ghost.is_dead = True
        with mock.patch.object(g, "EVERYONE", g.EVERYONE + [baby, ghost]):
            self.know((g.MIA, [g.ACQUAINTANCE], 5), (g.BELLA, [g.SPOUSE], 80), (g.LIN, [g.MOTHER], 10),
                      (g.DOG, [g.GOOD_FRIENDS], 90), (baby, [g.DAUGHTER], 50), (ghost, [g.ENEMY], -90))
            g.tap(g.ALEX, "phone_Social", self.TEXT)
            self.assertEqual(g.SHOWN[-1].names(), ["Lin", "Bella", "Mia"])
            ghost.household_id = g.HOUSEHOLD[0]        # a ghost who lives with the player
            self.assertIn("Olive", [s.first_name for s in game.contacts(g.ALEX)])

    def test_phone_without_contacts_or_key(self):
        self.know()
        g.tap(g.ALEX, "phone_Social", self.TEXT)
        self.assertIn("doesn't know anyone to text yet", g.SHOWN[-1].body_text())
        with mock.patch.object(flows, "has_ai", return_value=False):
            g.tap(g.ALEX, "phone_Social", self.TEXT)
        self.assertEqual(g.SHOWN[-1].title_text(), "Simulka AI needs a free AI")

    def test_phone_contacts_as_buttons_if_the_window_fails(self):
        self.know((g.LIN, [g.ACQUAINTANCE], 5))
        with mock.patch.object(g.UiSimPicker, "add_row", side_effect=RuntimeError("new patch")):
            g.tap(g.ALEX, "phone_Social", self.TEXT)
        g.SHOWN[-1].press("Lin Chen")
        self.assertEqual(g.SHOWN[-1].title_text(), "Text message: Alex to Lin")

    def test_phone_answer_failure_and_russian(self):
        flows.show_text(g.ALEX, g.MIA, {"ok": False, "error": "busy"})
        self.assertEqual(g.SHOWN[-1].body_text(), "Mia couldn't answer: busy")
        settings.set_value("language", "Russian")
        self.assertIn("Симулька AI: Написать СМС...", g.phone(g.ALEX)["phone_Social"])
        flows.show_text(g.ALEX, g.MIA, {"ok": True, "reply": "Привет"})
        self.assertEqual(g.SHOWN[-1].button_labels(), ["Ответить..."])

    # ------------------------------------------------------------ talking
    def test_talk_reply_loop(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Talk...")
        box = g.SHOWN[-1]
        self.assertEqual(box.body_text(), "What does Alex say to Mia?")
        self.assertEqual(box.text_ok(), "Say it")
        self.assertEqual(box.last_msg.text_input[0].max_length, 400)
        self.assertEqual(box.last_msg.text_input[0].height, 120)   # a few lines, not one
        box.type_and_ok("Hey, want to paint?")

        self.wait_for_dialog(3)
        # both lines go to the notification wall, as the Sims speaking
        said, answered = g.SHOWN[1], g.SHOWN[2]
        speech = g.UiDialogNotification.UiDialogNotificationVisualType.SPEECH
        self.assertEqual((said.title_text(), said.body_text(), said.visual_type), ("Alex Rivera", "Hey, want to paint?", speech))
        self.assertEqual((answered.title_text(), answered.visual_type), ("Mia Chen", speech))
        self.assertEqual(answered.body_text(), "Reply from gemini\n(Mia wants to laugh)")
        self.assertIs(said.icon[1], g.ALEX.get_sim_instance())      # each with the speaker's portrait
        self.assertIs(answered.icon[1], g.MIA.get_sim_instance())
        self.assertNotEqual(g.MIA.household_id, g.HOUSEHOLD[0])
        self.assertIs(answered.owner, g.ALEX)      # the message with the button belongs to the player's Sim
        self.assertEqual(self.bubbles("Alex") + self.bubbles("Mia"),
                         ["[SIMULKA:S#A64CC8@7]Hey, want to paint?", "[SIMULKA:S#A64CC8@7]Reply from gemini"])
        prompt = fake_ai.CALLS[-1][1]["messages"][1]["content"]
        for needle in ("Goofball", "Snob", "Hot Headed", "Painter level 4", "friendship 42/100",
                       "Good Friends", "Painter's Loft", "Willow Creek", "Tuesday", "18:05"):
            self.assertIn(needle, prompt)

        self.assertEqual(len(g.SHOWN), 3)    # SIM-038: and no window in the middle
        g.click(g.ALEX, g.MIA, "Simulka AI > Talk...")
        self.assertEqual(g.SHOWN[-1].body_text(), "What does Alex say to Mia?")
        g.SHOWN[-1].type_and_ok("Sure, let's go.")
        self.wait_for_dialog(6)
        self.assertIn("Hey, want to paint?", fake_ai.CALLS[-1][1]["messages"][1]["content"])  # memory
        self.assertIsNone(game._alarm[0])  # the answer timer stops when idle

    # SIM-058: the Reply button on a spoken answer
    def spoken(self, answer="Hi", nearby=True):
        flows.show_reply(g.ALEX, g.MIA, {"ok": True, "actor_line": "Hello", "reply": answer}, nearby)
        return g.SHOWN[-1]

    def assert_talk_box(self, actor="Alex", target="Mia"):
        box = g.SHOWN[-1]
        self.assertEqual((box.title_text(), box.body_text()),
                         ("%s to %s" % (actor, target), "What does %s say to %s?" % (actor, target)))
        return box

    def test_reply_button_goes_on_talking(self):
        game._bubble_movie[0] = True
        g.click(g.ALEX, g.MIA, "Simulka AI > Talk...")
        g.SHOWN[-1].type_and_ok("First line")
        for n, line in enumerate(["Second line", "Third line"], 1):
            self.wait_for_dialog(3 * n)
            said, answer = g.SHOWN[-2:]
            self.assertEqual((said.button_labels(), int(said.expand_behavior)), ([], 0))
            self.assertEqual((answer.button_labels(), int(answer.expand_behavior)), (["Reply..."], 1))
            self.assertEqual(answer.title_text(), "Mia Chen")
            answer.press("Reply...")
            self.assert_talk_box().type_and_ok(line)
        self.wait_for_dialog(9)
        self.assertEqual(len(g.SHOWN), 9)
        self.assertEqual(g.SHOWN[-1].button_labels(), ["Reply..."])
        for name, line in (("Alex", "Third line"), ("Mia", "Reply from gemini")):
            self.assertIn(line, self.bubbles(name)[-1])
        prompt = fake_ai.CALLS[-1][1]["messages"][1]["content"]
        self.assertIn("Second line", prompt)
        self.assertNotIn("by phone", prompt)

    def test_reply_button_after_quick_chat_in_russian(self):
        settings.set_value("language", "Russian")
        g.click(g.ALEX, g.MIA, "Симулька AI > Быстрый разговор...")
        g.SHOWN[-1].press("Пошутить")
        self.wait_for_dialog(3).press("Ответить...")
        self.assertEqual(g.SHOWN[-1].title_text(), "Alex — Mia")
        self.assertEqual(g.SHOWN[-1].last_msg.text_input[0].height, 120)

    def test_closing_a_spoken_answer_does_nothing(self):
        self.spoken().respond(-1)
        self.assertEqual(len(g.SHOWN), 2)

    def test_answer_still_shows_without_its_button(self):
        def no_text():
            raise RuntimeError("new patch")
        broken = {"the button can't be made": mock.patch.object(g.UiDialogResponse, "__init__", side_effect=no_text),
                  "the message with it can't be sent": mock.patch.object(
                      g.UiDialogNotification, "build_msg", autospec=True,
                      side_effect=lambda d, **kw: no_text() if d._additional_responses else None)}
        for name, patch in broken.items():
            with self.subTest(name), patch:
                del g.SHOWN[:]
                answer = self.spoken()
                self.assertEqual([d.body_text() for d in g.SHOWN], ["Hello", "Hi"])
                self.assertEqual(answer.button_labels(), [])

    def assert_mias_answer(self, answer, portrait=True):
        """Belongs to the player's Sim, but looks like Mia speaking."""
        self.assertIs(answer.owner, g.ALEX)
        self.assertEqual((answer.title_text(), answer.body_text()), ("Mia Chen", "Hi"))
        self.assertEqual((int(answer.visual_type), int(answer.information_level)), (1, 1))
        if portrait:
            self.assertIs(answer.icon[1], g.MIA.get_sim_instance() or g.MIA)
        else:
            self.assertIsNone(answer.icon)

    def test_answer_looks_like_the_other_sim_and_belongs_to_the_player(self):
        for nearby in (True, False):
            self.assert_mias_answer(self.spoken(nearby=nearby))
            said = g.SHOWN[-2]
            self.assertIs(said.owner, g.ALEX)
            self.assertIs(said.icon[1], g.ALEX.get_sim_instance())
            self.assertEqual((said.title_text(), said.body_text(), said.button_labels(), int(said.visual_type)),
                             ("Alex Rivera", "Hello", [], 1))

    def test_answer_keeps_its_look_when_sending_fails_first(self):
        build = g.UiDialogNotification.build_msg

        def refuse(when):
            def build_msg(dialog, **kwargs):
                if when(dialog):
                    raise RuntimeError("new patch")
                return build(dialog, **kwargs)
            return mock.patch.object(g.UiDialogNotification, "build_msg", build_msg)
        with refuse(lambda d: d._additional_responses):
            answer = self.spoken()
        self.assert_mias_answer(answer)
        self.assertEqual(answer.button_labels(), [])
        with refuse(lambda d: d.icon is not None):
            answer = self.spoken()
        self.assert_mias_answer(answer, portrait=False)
        self.assertEqual(answer.button_labels(), ["Reply..."])

    def test_answer_when_the_game_refuses_the_extra_arguments(self):
        real = g._Factory.default

        def default(factory, owner, **kwargs):
            if "visual_type" in kwargs:
                raise TypeError("unexpected keyword argument")
            return real(factory, owner, **kwargs)
        with mock.patch.object(g._Factory, "default", default):
            answer = self.spoken()
        self.assertIs(answer.owner, g.ALEX)
        self.assertIs(answer.icon[1], g.MIA.get_sim_instance())
        self.assertEqual((answer.title_text(), answer.button_labels()), ("Mia Chen", ["Reply..."]))
        answer.press("Reply...")
        self.assert_talk_box()

    def test_answer_arrives_when_a_sim_is_gone(self):
        for sim in (g.ALEX, g.MIA):
            with self.subTest("%s left the lot" % sim.first_name), mock.patch.object(sim, "sim", None):
                answer = self.spoken()
                self.assert_mias_answer(answer)
                self.assertIs(answer.sent_to, g.ALEX)
        with self.subTest("the player's Sim was removed from the game"), mock.patch.object(g.ALEX, "manager", None):
            del g.SHOWN[:]
            answer = self.spoken()
            self.assertEqual(len(g.SHOWN), 2)
            self.assert_mias_answer(answer)
            self.assertIsNone(answer.sent_to)       # the game then sends it without an owner

    def test_quick_chat_and_chat_command_answers_belong_to_the_player(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
        g.SHOWN[-1].press("Tell a joke")
        answers = [self.wait_for_dialog(3)]
        g.COMMANDS["chat"]("Mia", "Hello", _connection=1)
        answers.append(self.wait_for_dialog(5))
        for answer in answers:
            self.assertEqual((answer.title_text(), int(answer.visual_type)), ("Mia Chen", 1))
            self.assertIs(answer.owner, g.ALEX)
            self.assertIs(answer.icon[1], g.MIA.get_sim_instance())

    def test_a_thought_still_belongs_to_the_sim_who_thinks(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Thoughts")
        thought = self.wait_for_dialog(1)
        self.assertIs(thought.owner, g.MIA)
        self.assertIs(thought.icon[1], g.MIA.get_sim_instance())
        self.assertEqual(int(thought.visual_type), 0)

    def test_late_reply_when_a_sim_has_left(self):
        for sim in (g.MIA, g.ALEX):
            with self.subTest(sim.first_name):
                answer = self.spoken()
                with mock.patch.object(sim, "sim", None):
                    answer.press("Reply...")
                self.assertIn("%s isn't here right now" % sim.first_name, g.SHOWN[-1].body_text())
                self.assertEqual(g.SHOWN[-1].button_labels(), [])

    def test_late_reply_when_another_sim_is_played(self):
        answer = self.spoken()
        with mock.patch.object(sys.modules["services"], "active_sim_info", lambda: g.MIA):
            answer.press("Reply...")
        self.assert_talk_box()

    def test_late_reply_after_saving_in_another_slot(self):
        answer = self.spoken()
        self.assertEqual(g.save_game(33), 0)
        answer.press("Reply...")
        self.assert_talk_box()

    def test_late_reply_never_reaches_another_save(self):
        """Even one with the same Sims (an older copy): the game makes new objects for them."""
        shown_before = self.spoken()
        new_alex = g.FakeSimInfo(1, "Alex", "Rivera", [])
        new_mia = g.FakeSimInfo(2, "Mia", "Chen", [])
        old_alex, old_mia = g.ALEX, g.MIA
        with mock.patch.object(g, "ALEX", new_alex), mock.patch.object(g, "MIA", new_mia):
            g.SAVE_SLOT[0] = 44
            g.load_zone()
            count = len(g.SHOWN)
            shown_before.press("Reply...")              # the game forgot this window
            self.assertEqual(len(g.SHOWN), count)
            flows.show_reply(old_alex, old_mia, {"ok": True, "reply": "Late"})   # was on its way while loading
            g.SHOWN[-1].press("Reply...")
            self.assertIn("Mia isn't here right now", g.SHOWN[-1].body_text())
            self.assertEqual(ai.get_pair("44", "1", "2")["log"], [])
            self.spoken().press("Reply...")
            self.assert_talk_box()

    def test_reply_after_the_chat_command(self):
        for name, phone in (("Mia", False), ("Bella", True)):       # Bella isn't on this lot
            with self.subTest(name):
                del g.SHOWN[:]
                g.COMMANDS["chat"](name, "Hello", _connection=1)
                self.wait_for_dialog(2).press("Reply...")
                self.assert_talk_box(target=name).type_and_ok("And again")
                self.wait_for_dialog(5)
                self.assertEqual("texting each other by phone" in fake_ai.CALLS[-1][1]["messages"][1]["content"], phone)
                self.assertEqual(g.SHOWN[-1].title_text(), g.SHOWN[1].title_text())   # not "(text message)"

    def test_reply_button_works_once_and_closing_the_box_sends_nothing(self):
        answer = self.spoken()
        self.assertTrue(answer.press("Reply..."))
        self.assert_talk_box().cancel()
        self.assertFalse(answer.press("Reply..."))       # the message closed with the first click
        self.assertEqual(len(g.SHOWN), 3)
        self.assertEqual(fake_ai.CALLS, [])

    def test_only_a_spoken_answer_gets_the_talk_button(self):
        flows.show_reply(g.ALEX, g.MIA, {"ok": False, "error": "busy"})
        flows.show_text(g.ALEX, g.MIA, {"ok": False, "error": "busy"})
        self.assertEqual([d.button_labels() for d in g.SHOWN], [[], []])
        del g.SHOWN[:]
        g.click(g.ALEX, g.MIA, "Simulka AI > Thoughts")
        self.wait_for_dialog(1)
        g.click(g.ALEX, g.MIA, "Simulka AI > Notes")
        for d in g.SHOWN:
            self.assertEqual((d.button_labels(), int(d.expand_behavior)), ([], 0))
        flows.show_text(g.ALEX, g.MIA, {"ok": True, "reply": "Hey"})
        g.SHOWN[-1].press("Reply...")
        self.assertEqual(g.SHOWN[-1].title_text(), "Text message: Alex to Mia")

    def test_late_reply_when_the_other_sim_is_at_work_in_russian(self):
        settings.set_value("language", "Russian")
        answer = self.spoken()
        with mock.patch.object(g.MIA.sim, "hidden_flags", 1):      # still there, but hidden by the game
            answer.press("Ответить...")
        self.assertIn("Mia сейчас не здесь", g.SHOWN[-1].body_text())

    def test_late_reply_without_a_key(self):
        answer = self.spoken()
        with mock.patch.object(flows, "has_ai", return_value=False):
            answer.press("Reply...")
        self.assertEqual(g.SHOWN[-1].title_text(), "Simulka AI needs a free AI")

    def test_late_reply_when_the_game_cannot_say_who_is_in_it(self):
        answer = self.spoken()
        with mock.patch.object(sys.modules["services"], "sim_info_manager", lambda: None):
            answer.press("Reply...")
        self.assertIn("isn't here right now", g.SHOWN[-1].body_text())

    def test_reply_after_travelling_together(self):
        """The Sims stay the same objects. The old message is dead, one that came later works."""
        before = self.spoken()
        g.save_game(0)
        g.load_zone()
        count = len(g.SHOWN)
        self.assertFalse(before.press("Reply..."))
        self.assertEqual(len(g.SHOWN), count)
        self.spoken().press("Reply...")
        self.assert_talk_box()

    def test_russian_reply_is_fully_translated(self):
        settings.set_value("language", "Russian")
        g.click(g.ALEX, g.MIA, "Симулька AI > Сказать...")
        g.SHOWN[-1].type_and_ok("Привет!")
        self.wait_for_dialog(3)
        self.assertEqual(g.SHOWN[2].body_text(), "Reply from gemini\n(Mia хочет рассмеяться)")

    def test_every_gesture_has_both_languages(self):
        from simulka import texts
        for action in ai.ACTIONS[1:]:
            self.assertIn("action_" + action, texts.EN)
            self.assertIn("action_" + action, texts.RU)
        self.assertEqual(set(texts.EN), set(texts.RU))

    def test_empty_or_cancelled_text_sends_nothing(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Talk...")
        g.SHOWN[-1].type_and_ok("   ")
        g.click(g.ALEX, g.MIA, "Simulka AI > Talk...")
        g.SHOWN[-1].cancel()
        time.sleep(0.2)
        g.run_timers()
        self.assertEqual(fake_ai.CALLS, [])

    def test_quick_chat(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
        menu = g.SHOWN[-1]
        self.assertEqual(menu.button_labels(), ["Tell a joke", "Flirt", "Compliment", "Deep talk", "Gossip",
                                                "Comfort", "Start an argument", "Ask about their day",
                                                "Talk about the weather", "Discuss interests", "Ask about hobbies",
                                                "Ask what they dream about", "Cancel"])
        menu.press("Tell a joke")
        self.wait_for_dialog(3)
        self.assertEqual([(d.title_text(), d.body_text().split("\n")[0]) for d in g.SHOWN[1:]],
                         [("Alex Rivera", "Why did the chicken cross the road?"), ("Mia Chen", "Reply from gemini")])
        self.assertIn("tells Mia Chen a joke", fake_ai.CALLS[-1][1]["messages"][1]["content"])

    def test_ai_failure_shows_message(self):
        fake_ai.BEHAVIOUR.update(gemini="500", groq="500", ollama="500")
        g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
        g.SHOWN[-1].press("Flirt")
        msg = self.wait_for_dialog(2)
        self.assertIn("Mia couldn't answer", msg.body_text())

    # ------------------------------------------------------------ first run / settings
    def test_first_run_without_key_guides_player(self):
        with open(settings.path(), "w", encoding="utf-8") as fh:
            fh.write("gemini_key =\nuse_ollama = yes\ngemini_url = http://127.0.0.1:%d/gemini\n" % self.port)
        g.click(g.ALEX, g.MIA, "Simulka AI > Talk...")
        intro = g.SHOWN[-1]
        self.assertEqual(intro.title_text(), "Simulka AI needs a free AI")
        self.assertIn("aistudio.google.com/apikey", intro.body_text())
        self.assertIn("Russia, Belarus", intro.body_text())
        self.assertEqual(intro.button_labels(), ["Gemini key (free, main)...",
                                                 "Z.ai key (free; for Russia and Belarus)...",
                                                 "Use the free server without a key", "Close"])
        intro.press("Gemini key (free, main)...")
        box = g.SHOWN[-1]
        self.assertIn("Paste your Gemini key", box.body_text())
        box.type_and_ok(" AIzaPASTED_KEY_123456 \n")
        self.assertEqual(settings.load()["gemini_key"], "AIzaPASTED_KEY_123456")
        check = self.wait_for_dialog(len(g.SHOWN) + 1)
        self.assertEqual(check.title_text(), "Connection check")
        self.assertIn("Gemini: works", check.body_text())
        self.assertEqual(fake_ai.CALLS[-1][0], "gemini")

    def test_first_run_free_server_without_any_key(self):
        with open(settings.path(), "w", encoding="utf-8") as fh:
            fh.write("gemini_key =\nuse_ollama = no\nfree_url = http://127.0.0.1:%d/free\n" % self.port)
        g.click(g.ALEX, g.MIA, "Simulka AI > Talk...")
        g.SHOWN[-1].press("Use the free server without a key")
        self.assertEqual(settings.load()["use_free_server"], "yes")
        check = self.wait_for_dialog(len(g.SHOWN) + 1)
        self.assertIn("OVHcloud: works", check.body_text())
        g.click(g.ALEX, g.ALEX, "Simulka AI > Settings...")
        menu = g.SHOWN[-1]
        self.assertIn("OVHcloud", menu.body_text())
        menu.press("Stop using the free server without a key")
        self.assertEqual(settings.load()["use_free_server"], "no")

    def test_zai_key_from_settings(self):
        g.click(g.ALEX, g.ALEX, "Simulka AI > Settings...")
        g.SHOWN[-1].press("Z.ai key (free; for Russia and Belarus)...")
        box = g.SHOWN[-1]
        self.assertIn("z.ai/manage-apikey/apikey-list", box.body_text())
        box.type_and_ok("0123456789abcdef.ZAIKEY")
        self.assertEqual(settings.load()["zai_key"], "0123456789abcdef.ZAIKEY")

    def test_gigachat_key_from_settings(self):
        g.click(g.ALEX, g.ALEX, "Simulka AI > Settings...")
        g.SHOWN[-1].press("GigaChat key (Sber; free, for Russia)...")
        box = g.SHOWN[-1]
        self.assertIn("developers.sber.ru/studio", box.body_text())
        box.type_and_ok("01234567-89ab-cdef-0123-456789abcdef")       # the Client ID, a likely mix-up
        self.assertIn("not the Client ID", g.SHOWN[-1].body_text())
        self.assertEqual(settings.load()["gigachat_key"], "")
        g.click(g.ALEX, g.ALEX, "Simulka AI > Settings...")
        g.SHOWN[-1].press("GigaChat key (Sber; free, for Russia)...")
        g.SHOWN[-1].type_and_ok("Basic " + fake_ai.GIGA_KEY)
        self.assertEqual(settings.load()["gigachat_key"], fake_ai.GIGA_KEY)
        self.assertIn("GigaChat: works", self.wait_for_dialog(len(g.SHOWN) + 1).body_text())

    def test_bad_key_is_refused(self):
        g.click(g.ALEX, g.ALEX, "Simulka AI > Settings...")
        g.SHOWN[-1].press("Gemini key (free, main)...")
        g.SHOWN[-1].type_and_ok("oops")
        self.assertIn("doesn't look like a full key", g.SHOWN[-1].body_text())
        self.assertEqual(settings.load()["gemini_key"], "AIzaFAKEKEY_0123456789")

    def test_settings_menu(self):
        g.click(g.ALEX, g.ALEX, "Simulka AI > Settings...")
        menu = g.SHOWN[-1]
        self.assertIn("Gemini > Groq > Ollama", menu.body_text())
        self.assertEqual(menu.button_labels()[-1], "Close")
        menu.press("Language Sims speak...")
        page = g.SHOWN[-1]
        self.assertIn("Now: English", page.body_text())
        self.assertEqual(page.button_labels(), ["English", "Русский (Russian)", "Cancel"])
        page.press("Русский (Russian)")
        self.assertEqual(settings.load()["language"], "Russian")
        self.assertIn("Теперь симы говорят: Russian.", g.SHOWN[-1].body_text())
        g.click(g.ALEX, g.ALEX, "Симулька AI > Настройки...")
        self.assertEqual(g.SHOWN[-1].title_text(), "Настройки Симульки AI")
        fake_ai.BEHAVIOUR["groq"] = "401"
        g.SHOWN[-1].press("Проверить подключение")
        self.assertEqual(g.SHOWN[-1].body_text(), "Проверяю ключи, несколько секунд...")
        check = self.wait_for_dialog(len(g.SHOWN) + 1)
        self.assertEqual(check.title_text(), "Проверка подключения")
        self.assertIn("Ключ Groq не подходит", check.body_text())
        self.assertIn("Gemini: работает", check.body_text())
        g.click(g.ALEX, g.ALEX, "Симулька AI > Настройки...")
        g.SHOWN[-1].press("Язык, на котором говорят симы...")
        self.assertIn("Сейчас: Russian", g.SHOWN[-1].body_text())
        g.SHOWN[-1].press("English")
        self.assertEqual(settings.load()["language"], "English")
        self.assertEqual(g.SHOWN[-1].body_text(), "Sims will now speak English.")

    # ------------------------------------------------------------ memory
    def test_memory_menu(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Talk...")
        g.SHOWN[-1].type_and_ok("Hi")
        self.wait_for_dialog(2)

        g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
        g.SHOWN[-1].press("Add a note about Mia...")
        g.SHOWN[-1].type_and_ok("secretly loves jazz")
        g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
        g.SHOWN[-1].press("Add a story note for this save...")
        g.SHOWN[-1].type_and_ok("It always rains")
        g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
        g.SHOWN[-1].press("Gossip")
        self.wait_for_dialog(len(g.SHOWN) + 1)
        prompt = fake_ai.CALLS[-1][1]["messages"][1]["content"]
        self.assertIn("Mia Chen: secretly loves jazz", prompt)
        self.assertIn("It always rains", prompt)

        g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
        g.SHOWN[-1].press("Undo the last exchange")
        self.assertEqual(g.SHOWN[-1].body_text(), "Removed the last exchange.")
        g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
        g.SHOWN[-1].press("Forget the whole conversation")
        g.SHOWN[-1].ok()  # confirm
        self.assertEqual(g.SHOWN[-1].body_text(), "Memory cleared.")
        self.assertEqual(ai.get_pair("7", "1", "2")["log"], [])

    def test_note_that_cant_be_saved_or_deleted(self):
        """SIM-045: the player is told, nothing is lost, and the text needn't be typed again."""
        ai.add_note("7", "2", "the old note")
        for language, words in (("English", ("Simulka AI > Memory & Notes...", "Add a note about Mia...", "not saved",
                                             "Delete notes about Mia", "not deleted", "Note saved.")),
                                ("Russian", ("Симулька AI > Память и заметки...", "Заметка про сима: Mia...",
                                             "не сохранена", "Удалить заметки про сима: Mia", "не удалены",
                                             "Заметка сохранена."))):
            menu, add, not_saved, delete, not_deleted, saved = words
            settings.set_value("language", language)
            for kind in ("read", "replace"):
                with self.subTest(language=language, kind=kind):
                    text = "loves {jazz} %s %s" % (language, kind)
                    g.click(g.ALEX, g.MIA, menu)
                    g.SHOWN[-1].press(add)
                    del g.SHOWN[:-1]
                    with Held("notes.json", kinds=(kind,)):
                        g.SHOWN[-1].type_and_ok(text)
                    self.assertIn(not_saved, g.SHOWN[-2].body_text())
                    self.assertIn(text, g.SHOWN[-2].body_text())
                    self.assertNotIn(saved, [d.body_text() for d in g.SHOWN])
                    filled_in = g.SHOWN[-1].last_msg.text_input[0].initial_value   # what the game is sent
                    self.assertIsInstance(filled_in, g.RawText)
                    self.assertEqual(filled_in, text)
                    self.assertNotIn(text, ai.get_notes("7")["sims"]["2"])
                    g.SHOWN[-1].type_and_ok(text)
                    self.assertEqual(g.SHOWN[-2].body_text(), saved)
                    self.assertEqual(ai.get_notes("7")["sims"]["2"][0], "the old note")
                    self.assertEqual(ai.get_notes("7")["sims"]["2"][-1], text)
                    g.SHOWN[-1].press(delete)
                    with Held("notes.json", kinds=(kind,)):
                        g.SHOWN[-1].ok()
                    self.assertIn(not_deleted, g.SHOWN[-1].body_text())
                    self.assertEqual(ai.get_notes("7")["sims"]["2"][0], "the old note")

    def test_notes_that_cant_be_read_are_not_called_missing(self):
        ai.add_note("7", "2", "the old note")
        with Held("notes.json"):
            for option in ("Simulka AI > Notes", "Simulka AI > Memory & Notes..."):
                g.click(g.ALEX, g.MIA, option)
                self.assertIn("Nothing is lost", g.SHOWN[-1].body_text())
                self.assertNotIn("No notes", g.SHOWN[-1].body_text())

    def test_slot_that_still_waits_for_its_notes_says_so(self):
        self.fresh_memory()
        self.play(1)
        self.note("the first note")
        with Held(os.path.join("save_1", "notes.json")):
            g.save_game(5)
            for own in ([], ["written meanwhile"]):
                for text in own:
                    ai.add_note(game.save_id(), "2", text)
                for option in ("Simulka AI > Notes", "Simulka AI > Memory & Notes..."):
                    del g.SHOWN[:]
                    g.click(g.ALEX, g.MIA, option)
                    shown = "\n".join(d.body_text() for d in g.SHOWN)
                    self.assertIn("Nothing is lost", shown)
                    self.assertNotIn("No notes", shown)
                    for text in own:
                        self.assertIn("- " + text, shown)
        text = self.notes()
        self.assertIn("- the first note\n- written meanwhile", text)
        self.assertNotIn("Nothing is lost", text)

    def test_saving_loading_and_travel_while_files_are_held(self):
        self.fresh_memory()
        self.play(31)
        self.note("remember me")
        with Held(".json"):
            self.assertEqual(g.save_game(32), 0)
            g.load_zone()
            g.save_game(0)
            g.load_zone()
        g.SAVE_SLOT[0] = 32
        self.assertIn("- remember me", self.notes())

    def test_slot_saved_over_while_its_files_are_held(self):
        """The game that was saved over must not show up in the one that took its slot."""
        self.fresh_memory()
        self.play(5)
        self.note("the old game")
        ai.add_note("5", "world", "the old game's story")
        self.restart()
        self.play(3, household=20, game_no=1)
        self.note("the new game")
        with Held("save_5" + os.sep):
            self.assertEqual(g.save_game(5), 0)
        text = self.notes()
        self.assertIn("- the new game", text)
        self.assertNotIn("the old game's story", text)

    def test_two_branches_of_a_game_stay_apart_while_files_are_held(self):
        """Save As made two slots of one game; the first is later saved over the second."""
        self.fresh_memory()
        self.play(1)
        self.note("in both")
        g.save_game(5)
        self.note("only in the second")
        self.restart()
        self.play(1)
        with Held("save_5" + os.sep):
            g.save_game(5)
        text = self.notes()
        self.assertIn("- in both", text)
        self.assertNotIn("only in the second", text)

    def test_late_copy_never_comes_from_another_game(self):
        """Save As couldn't copy the memory; then another game is saved over the first slot."""
        self.fresh_memory()
        self.play(1)
        self.note("the first game")
        with Held("save_1" + os.sep):
            g.save_game(5)
        self.restart()
        self.play(9, household=30, game_no=2)
        g.load_zone()
        ai.add_note("9", "world", "the other game's story")
        g.save_game(1)
        self.restart()
        self.play(5)
        g.load_zone()
        text = self.notes()
        self.assertNotIn("the other game's story", text)
        self.assertIn("- the first game", text)

    def test_saving_back_before_the_late_copy_loses_nothing(self):
        """Save As couldn't copy the notes, a thought came up, and the game is saved to its first slot again."""
        self.fresh_memory()
        self.play(1)
        self.note("the first note")
        with Held(os.path.join("save_1", "notes.json")):
            g.save_game(5)
            ai.add_thought(game.save_id(), "2", "a thought")
        g.save_game(1)
        self.assertIn("- the first note", self.notes())

    def save_over_another_game(self):
        """The usual "save over another game", then a restart: the notes shown in that slot."""
        self.play(5, game_no=1)
        self.note("from the old game")
        self.play(6, household=20, game_no=2)
        self.note("from the new game")
        g.save_game(5, auto_save_slot=90)
        shown = [self.notes()]
        self.restart()
        self.play(90, household=20, game_no=2)
        shown.append(self.notes())
        return shown

    def test_a_players_own_copies_in_the_memory_folder_change_nothing(self):
        """A folder renamed to save_9.old, or a zip of one, as a backup."""
        for name in ("save_9.old", "save_9.bak", "save_9.zip", "save_5.old", "save_5.1"):
            with self.subTest(name=name):
                self.fresh_memory()
                os.makedirs(self.folder(""))
                if name.endswith(".zip"):
                    with open(self.folder(name), "wb") as fh:
                        fh.write(b"PK")
                else:
                    ai._write_json(os.path.join(self.folder(name), "notes.json"), {"world": ["a backup"], "sims": {}})
                for text in self.save_over_another_game():
                    self.assertIn("- from the new game", text)
                    self.assertNotIn("from the old game", text)
                    self.assertNotIn("a backup", text)
                self.assertTrue(os.path.exists(self.folder(name)))

    def test_new_folder_that_cant_get_its_name(self):
        """Another program looks into the folder just made, so Windows refuses to rename it. The slot
        must still get this game's notes: not none, and not those of another branch."""
        real_rename = os.rename

        def rename(src, dst, **kwargs):
            if str(src).endswith(".tmp"):
                raise PermissionError(13, "The process cannot access the file", src)
            return real_rename(src, dst, **kwargs)

        def add(text):
            ai.add_note(game.save_id(), "world", text)
        for auto in (None, 90):
            with self.subTest(auto=auto):
                self.fresh_memory()
                self.play(auto or 5, household=20, game_no=1)
                add("another game")
                self.restart()
                self.play(1)
                add("everyone is a vampire")
                with mock.patch("os.rename", rename):
                    self.assertEqual(g.save_game(1 if auto else 5, auto_save_slot=auto), 0)
                self.restart()
                self.play(auto or 5)
                self.assertEqual(ai.get_notes(game.save_id())["world"], ["everyone is a vampire"])
        self.fresh_memory()
        self.play(1)
        self.note("in all three")
        g.save_game(2)
        g.save_game(3)
        self.note("only in the third")
        self.restart()
        self.play(1)
        with mock.patch("os.rename", rename):
            g.save_game(2)
        text = self.notes()
        self.assertIn("- in all three", text)
        self.assertNotIn("only in the third", text)

    def test_late_copy_file_with_something_else_in_it(self):
        """In one save's folder: the other saves must work as always."""
        for raw in (b"", b"\0" * 20, b"{oops", b"[]", b"null", b"5", b'["save_1"]', b'{"save_1": 5}',
                    b'{"save_7": null}', b'{"save_8": null}'):
            with self.subTest(raw=raw):
                self.fresh_memory()
                ai.add_note("7", "9001", "a third game")
                ai.add_note("8", "9001", "a third game")
                with open(os.path.join(self.folder("save_8"), ai.OWES), "wb") as fh:
                    fh.write(b'{"save_7": null}')
                with open(os.path.join(self.folder("save_7"), ai.OWES), "wb") as fh:
                    fh.write(raw)
                for text in self.save_over_another_game():
                    self.assertIn("- from the new game", text)
                    self.assertNotIn("from the old game", text)
                self.assertEqual(ai.get_notes("7")["sims"]["9001"], ["a third game"])

    def test_setting_that_cant_be_saved(self):
        """SIM-046: every place that changes a setting says when it wasn't saved."""
        for language, words in (("English", "The setting was not saved"), ("Russian", "Настройка не сохранена")):
            settings.set_value("language", language)
            with open(settings.path(), "rb") as fh:
                before = fh.read()

            def enter_key():
                flows.ask_key("gemini")
                g.SHOWN[-1].type_and_ok("AIzaANOTHER_KEY_123456")
            for change in (enter_key, lambda: flows.set_language("Polish"), lambda: flows.set_thoughts("off"),
                           lambda: flows.set_bubble_seconds(15), flows.toggle_free_server):
                for kind in ("read", "replace"):
                    with Held("Simulka_Settings.txt", kinds=(kind,)):
                        change()
                    self.assertIn(words, g.SHOWN[-1].body_text())
                    with open(settings.path(), "rb") as fh:
                        self.assertEqual(fh.read(), before)

    def test_notes_survive_the_first_save_of_a_new_game(self):
        """SIM-017: notes written in a new game vanished once the game was saved."""
        from simulka import game
        try:
            g.SAVE_SLOT[0] = 0                     # a new game, never saved
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            g.SHOWN[-1].press("Add a note about Mia...")
            g.SHOWN[-1].type_and_ok("is afraid of the dark")
            self.assertIn("- is afraid of the dark", g.SHOWN[-1].body_text())
            g.SAVE_SLOT[0] = 31                    # the player saves: the game now has a slot
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            self.assertIn("- is afraid of the dark", g.SHOWN[-1].body_text())
            g.SHOWN[-1].press("Add a note about Mia...")
            g.SHOWN[-1].type_and_ok("likes tea")
            game._last_save.update(id=None, household=None, sims=None)   # quit the game, start it again, load
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            self.assertIn("- is afraid of the dark\n- likes tea", g.SHOWN[-1].body_text())
            g.SAVE_SLOT[0] = 32                    # "Save As" a new slot: same game, same notes
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            self.assertIn("- is afraid of the dark\n- likes tea", g.SHOWN[-1].body_text())
            g.SAVE_SLOT[0] = 31                    # the older slot still has its own copy
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            self.assertIn("- likes tea", g.SHOWN[-1].body_text())
        finally:
            g.SAVE_SLOT[0] = 7
            game._last_save.update(id=None, household=None, sims=None)

    def test_notes_lost_by_older_versions_come_back(self):
        """Notes an older Simulka kept for an unsaved game reappear once that game is loaded."""
        from simulka import game
        game._last_save.update(id=None, household=None, sims=None)
        ai.add_note("household_10", "2", "plays the violin")         # left behind by 0.11.0
        ai.add_note("household_10", "world", "The town has a lake")
        ai.add_note("44", "2", "written after saving")
        try:
            g.SAVE_SLOT[0] = 44
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            body = g.SHOWN[-1].body_text()
            self.assertIn("- plays the violin\n- written after saving", body)
            self.assertIn("- The town has a lake", body)
            del g.SHOWN[:]
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")   # merged once, not again
            self.assertEqual(g.SHOWN[-1].body_text().count("plays the violin"), 1)
        finally:
            g.SAVE_SLOT[0] = 7
            game._last_save.update(id=None, household=None, sims=None)

    def test_another_save_keeps_its_own_notes(self):
        from simulka import game
        game._last_save.update(id=None, household=None, sims=None)
        ai.add_note("51", "2", "only in save 51")
        ai.add_note("52", "2", "only in save 52")
        try:
            g.SAVE_SLOT[0] = 51
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            g.SAVE_SLOT[0] = 52                    # the player loads a different save
            g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
            body = g.SHOWN[-1].body_text()
            self.assertIn("only in save 52", body)
            self.assertNotIn("only in save 51", body)
        finally:
            g.SAVE_SLOT[0] = 7
            game._last_save.update(id=None, household=None, sims=None)

    # ------------------------------------------------------------ notes follow the game when it is saved
    def fresh_memory(self):
        import shutil
        from simulka import game
        shutil.rmtree(os.path.join(core.data_dir(), "memory"), ignore_errors=True)
        game._last_save.update(id=None, household=None, sims=None)

    def play(self, slot, household=10, game_no=0):
        """Load a game: its slot (0 = new, never saved), the household played, which game it is."""
        g.SAVE_SLOT[0], g.HOUSEHOLD[0], g.GAME[0] = slot, household, game_no

    def note(self, text):
        g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
        g.SHOWN[-1].press("Add a note about Mia...")
        g.SHOWN[-1].type_and_ok(text)

    def notes(self):
        g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
        return g.SHOWN[-1].body_text()

    def restart(self):
        from simulka import game
        game._last_save.update(id=None, household=None, sims=None)

    def tearDown(self):
        g.RELATIONS.clear()
        flows._last_auto[0] = time.time()
        for sim in g.EVERYONE:
            sim.age.name = "YOUNGADULT"
        g.SAVE_SLOT[0], g.HOUSEHOLD[0], g.GAME[0] = 7, 10, 0
        g.PersistenceService.FAIL[0] = False
        self.fresh_memory()

    def test_client_steps_note_survives_switching_saves(self):
        """Note in save A, save, load save B, note there, load A again (it crashed), restart,
        load A: A's note is there, B's isn't. Before 0.13.1 it was lost after "Save As", or
        when A was a new game and B was played by the same household."""
        cases = [(a_new, save_as, b_same_household)
                 for a_new in (False, True) for save_as in (False, True) for b_same_household in (False, True)
                 if not (a_new and save_as)]
        for a_new, save_as, b_same_household in cases:
            with self.subTest(a_new_game=a_new, save_as=save_as, b_same_household=b_same_household):
                self.fresh_memory()
                self.play(0 if a_new else 31)
                self.note("note in A")
                a_slot = 32 if (a_new or save_as) else 31
                self.assertEqual(g.save_game(a_slot), 0)
                self.play(40, household=10 if b_same_household else 20, game_no=1)
                self.note("note in B")
                self.assertIn("note in B", self.notes())
                self.restart()                                  # the crash
                self.play(a_slot)
                body = self.notes()
                self.assertIn("- note in A", body)
                self.assertNotIn("note in B", body)

    def test_saving_over_another_game_takes_its_place(self):
        self.fresh_memory()
        self.play(50, game_no=1)
        self.note("from the old game")
        self.play(60, household=20, game_no=2)
        self.note("from the new game")
        g.save_game(50)                                       # saved over the old game's slot
        self.restart()
        self.play(50, household=20, game_no=2)
        body = self.notes()
        self.assertIn("from the new game", body)
        self.assertNotIn("from the old game", body)
        self.assertTrue(os.path.isdir(os.path.join(core.data_dir(), "memory", "save_50_replaced")))

    def test_autosave_slot_gets_the_notes_too(self):
        self.fresh_memory()
        self.play(31)
        self.note("remember me")
        g.save_game(31, auto_save_slot=90)
        self.restart()
        self.play(90)
        self.assertIn("- remember me", self.notes())

    def test_travel_keeps_the_notes(self):
        self.fresh_memory()
        self.play(31)
        self.note("before travel")
        g.save_game(0)                                        # the temporary save made for travel
        self.assertEqual(g.SAVE_SLOT[0], 0)
        self.assertIn("- before travel", self.notes())
        self.note("after travel")
        self.restart()
        self.play(31)
        self.assertIn("- before travel\n- after travel", self.notes())

    def test_failed_save_moves_nothing(self):
        self.fresh_memory()
        self.play(31)
        self.note("stays in 31")
        g.PersistenceService.FAIL[0] = True
        g.save_game(32)
        self.assertFalse(os.path.isdir(os.path.join(core.data_dir(), "memory", "save_32")))

    def test_notes_left_under_an_older_slot_come_back(self):
        """Memory that 0.13.0 and older left behind after "Save As" is found by the Sims it's about."""
        self.fresh_memory()
        ai.add_note("31", "2", "left behind in slot 31")     # game 0, Mia's id is 2
        ai.add_note("77", "1002", "another game")             # game 1: different Sim ids
        self.play(32)
        body = self.notes()
        self.assertIn("- left behind in slot 31", body)
        self.assertNotIn("another game", body)

    def folder(self, name):
        return os.path.join(core.data_dir(), "memory", name)

    def moved_house(self, save):
        """Save 31 is loaded, the notes aren't opened, the Sim moves (new household, temporary slot 0)."""
        self.play(31)
        g.load_zone()
        if save:
            g.save_game(0)
        g.SAVE_SLOT[0], g.HOUSEHOLD[0] = 0, 99
        g.load_zone()

    def test_moving_house_keeps_the_notes(self):
        """SIM-042: also when another mod keeps us from hearing about saves."""
        for hooked in (True, False):
            with self.subTest(hooked=hooked):
                self.fresh_memory()
                ai.add_note("31", "2", "before the move")
                self.moved_house(hooked)
                self.assertIn("- before the move", self.notes())
                self.note("after the move")
                for _ in range(3):                             # saved again and again in the new house
                    g.save_game(31)
                    g.save_game(0)
                    self.assertIn("- before the move\n- after the move", self.notes())
                g.save_game(31)
                self.restart()
                self.play(31, household=99)
                self.assertIn("- before the move\n- after the move", self.notes())
                self.assertFalse([n for n in os.listdir(self.folder("")) if "household" in n or "replaced" in n])

    def test_switching_households_in_a_new_game_keeps_the_notes(self):
        self.fresh_memory()
        self.play(0)
        self.note("no slot yet")
        self.play(0, household=99)
        self.assertIn("- no slot yet", self.notes())
        g.save_game(33)
        self.assertIn("- no slot yet", self.notes())

    def test_save_never_replaces_its_own_notes_with_leftovers(self):
        """What build 20 did on every save after a move: old household memory over the save's own."""
        self.fresh_memory()
        ai.add_note("31", "2", "the real note")
        ai.add_note("household_99", "2", "leftover")
        os.makedirs(self.folder("save_household_99_moved_to_31"))
        self.assertTrue(ai.follow_save("household_99", ["31"], ["1", "2"]))
        self.assertEqual(ai.get_notes("31")["sims"]["2"], ["leftover", "the real note"])
        self.assertFalse(ai.follow_save("household_98", ["31"], ["1", "2"]))      # nothing to bring: nothing lost
        self.assertEqual(len(ai.get_notes("31")["sims"]["2"]), 2)

    def test_memory_lost_by_build_20_comes_back_once(self):
        self.fresh_memory()
        ai.add_note("31", "2", "newest")
        ai.add_note("31_replaced", "2", "pushed aside")
        ai.add_note("household_98_moved_to_31", "2", "from the first move")
        ai.add_note("household_97", "2", "stuck")
        ai.add_note("household_96", "1002", "another game")
        ai.add_note("household_95_moved_to_44", "2", "went to another save")
        ai.put_pair("31_replaced", "1", "2", {"summary": "They met.", "log": [{"who": "A", "text": "old", "t": 1}]})
        ai.put_pair("31", "1", "2", {"summary": "", "log": [{"who": "A", "text": "new", "t": 5}]})
        self.play(31)
        body = self.notes()
        for text in ("newest", "pushed aside", "from the first move", "stuck"):
            self.assertIn("- " + text, body)
        self.assertNotIn("another", body)
        pair = ai.get_pair("31", "1", "2")
        self.assertEqual((pair["summary"], [x["text"] for x in pair["log"]]), ("They met.", ["old", "new"]))
        self.assertTrue(os.path.isdir(self.folder("save_household_96")))
        ai.clear_notes("31", "2")                              # deleted by the player: stays deleted
        self.restart()
        self.assertNotIn("pushed aside", self.notes())

    def delete_everything(self, save):
        ai.clear_notes(save, "2")
        ai.reset_pair(save, "1", "2")

    def test_deleted_memory_stays_deleted_in_the_autosave_slot(self):
        """A new game's first save, then everything is deleted and saved again."""
        for main in ("5", "95"):                               # named before and after the autosave slot
            for load in (main, "90"):
                with self.subTest(main=main, load=load):
                    self.fresh_memory()
                    self.play(0)
                    self.note("deleted one")
                    ai.put_pair("household_10", "1", "2", {"summary": "They met.", "log": []})
                    g.save_game(int(main), auto_save_slot=90)
                    self.assertIn("deleted one", self.notes())
                    self.delete_everything(main)
                    self.note("fresh")
                    g.save_game(int(main), auto_save_slot=90)
                    self.restart()
                    self.play(int(load))
                    self.notes()
                    self.assertEqual(ai.get_notes(load)["sims"], {"2": ["fresh"]})
                    self.assertFalse(ai.get_pair(load, "1", "2")["summary"])

    def test_old_folders_come_back_but_not_what_this_version_puts_aside(self):
        """Also when a new game is saved before recover.json exists, and when an old spare's name is used again."""
        self.fresh_memory()
        ai.add_note("60_replaced", "2", "pushed aside")
        ai.add_note("household_97", "2", "stuck")
        ai.add_note("90_replaced", "1002", "another game")
        self.play(0)
        self.note("deleted one")
        for _ in range(2):
            g.save_game(5, auto_save_slot=90)
        self.delete_everything("5")
        self.note("fresh")
        g.save_game(5, auto_save_slot=90)                      # save_90_replaced now has the deleted note
        self.assertEqual(ai.get_notes("90_replaced")["sims"], {"2": ["deleted one"]})
        self.restart()
        self.play(90)
        body = self.notes()
        self.assertIn("- fresh", body)
        self.assertIn("- stuck", body)
        self.assertNotIn("deleted one", body)
        self.restart()
        self.play(60)
        self.assertIn("- pushed aside", self.notes())

    def test_deleted_memory_stays_deleted_in_every_slot(self):
        """Several autosaves, "Save As" and a second new game, with each state recover.json can be in."""
        for listed in (None, b"[]", b'["save_household_10", "save_90_replaced"]', b"{oops", b"", b"\0" * 9):
            for main in (5, 95):                               # named before and after the autosave slots
                with self.subTest(listed=listed, main=main):
                    self.fresh_memory()
                    if listed is not None:
                        os.makedirs(self.folder(""))
                        with open(self.folder("recover.json"), "wb") as fh:
                            fh.write(listed)
                    slots = {}
                    for game_no, household, slot in ((0, 10, main), (1, 20, 60)):
                        me, mia = str(1 + 1000 * game_no), str(2 + 1000 * game_no)
                        self.restart()
                        self.play(0, household, game_no)
                        self.note("deleted one")
                        ai.put_pair("household_%d" % household, me, mia, {"summary": "They met.", "log": []})
                        ai.add_thought("household_%d" % household, mia, "a thought")
                        for auto in (90, 91):
                            g.save_game(slot, auto_save_slot=auto)
                        self.notes()
                        ai.clear_notes(str(slot), mia)
                        ai.reset_pair(str(slot), me, mia)
                        self.note("fresh")
                        for auto in (90, 91):
                            g.save_game(slot + 1, auto_save_slot=auto)      # "Save As"
                        slots.update({s: (household, game_no) for s in (slot, slot + 1, 90, 91)})
                    for slot, (household, game_no) in sorted(slots.items()):
                        self.restart()
                        self.play(slot, household, game_no)
                        self.notes()
                        me, mia = str(1 + 1000 * game_no), str(2 + 1000 * game_no)
                        self.assertEqual(ai.get_notes(slot)["sims"], {mia: ["fresh"]}, slot)
                        self.assertFalse(ai.get_pair(slot, me, mia)["summary"], slot)
                        self.assertEqual(ai.get_thoughts(slot, mia), ["a thought"], slot)

    def test_save_hook_goes_around_another_mods_wrapper(self):
        """28 December: another mod's plain function around save_game_gen; ours wasn't installed."""
        from services.persistence_service import PersistenceService
        ours = PersistenceService.save_game_gen
        try:
            real = ours.__wrapped__
            PersistenceService.save_game_gen = lambda self, *a, **k: real(self, *a, **k)
            del game._save_hooked[:]
            self.assertTrue(game.install_save_hook())
            self.fresh_memory()
            self.play(31)
            self.note("follows")
            self.assertEqual(g.save_game(32), 0)
            self.assertEqual(ai.get_notes("32")["sims"]["2"], ["follows"])
        finally:
            PersistenceService.save_game_gen = ours

    def test_save_hook_is_installed_once(self):
        from services.persistence_service import PersistenceService
        g.load_zone()
        g.load_zone()
        hook = PersistenceService.save_game_gen
        self.assertTrue(hook._simulka)
        self.assertFalse(getattr(hook.__wrapped__, "_simulka", False))

    # ------------------------------------------------------------ SIM-047: several answers at once
    def tell(self, text, actor=g.ALEX, target=g.MIA):
        g.click(actor, target, "Simulka AI > Talk...")
        g.SHOWN[-1].type_and_ok(text)

    def memory_menu(self, option):
        """What the player is told after this option of Memory & Notes on Mia."""
        g.click(g.ALEX, g.MIA, "Simulka AI > Memory & Notes...")
        g.SHOWN[-1].press(option)
        if option == "Forget the whole conversation":
            g.SHOWN[-1].ok()
        return g.SHOWN[-1].body_text()

    def forget(self):
        return self.memory_menu("Forget the whole conversation")

    def said(self, save=None):
        return [line["text"] for line in ai.get_pair(save or game.save_id(), "1", "2")["log"]]

    def talked(self, *texts):
        """These were said and answered before."""
        pair, now = ai.get_pair(game.save_id(), "1", "2"), time.time()
        for text in texts:
            pair["log"] += [{"who": "Alex Rivera", "text": text, "t": now},
                            {"who": "Mia Chen", "text": "re: " + text, "t": now}]
        ai.put_pair(game.save_id(), "1", "2", pair)

    def slow_ai(self):
        """Every request waits until the test answers it."""
        with open(settings.path(), "w", encoding="utf-8") as fh:
            fh.write(fake_ai.settings_text(self.port, groq="", ollama="no", extra="memory_lines = 12\n"))
        slow = SlowAI()
        patch = mock.patch.object(ai, "call_provider", slow)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(slow.close)
        return slow

    def test_messages_sent_before_the_answers_are_all_remembered(self):
        orders = [(0, 1, 2, 3, 4), (4, 3, 2, 1, 0), (2, 0, 4, 1, 3)]
        for order in orders:
            with self.subTest(order=order):
                self.fresh_memory()
                self.talked("before")
                slow = self.slow_ai()
                self.tell("one")
                self.tell("two", g.MIA, g.ALEX)                # the other way round
                g.COMMANDS["chat"]("Mia", "three", _connection=1)
                flows.start_text(g.ALEX, g.MIA)                # the phone
                g.SHOWN[-1].type_and_ok("four")
                g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
                g.SHOWN[-1].press("Tell a joke")
                parts = ['"one"', '"two"', '"three"', '"four"', "tells Mia Chen a joke"]
                for n in order:
                    slow.answer(parts[n], '{"actor_line": "a joke", "reply": "answer %d"}' % n)
                    end = time.time() + 5
                    while "answer %d" % n not in self.said() and time.time() < end:
                        time.sleep(0.005)
                game.worker.wait_all()
                words = ["one", "two", "three", "four", "a joke"]
                self.assertEqual(self.said(), ["before", "re: before"] +
                                 [x for n in order for x in (words[n], "answer %d" % n)])

    def test_undo_and_forget_while_an_answer_is_on_its_way(self):
        for option, left in (("Undo the last exchange", ["first", "re: first"]),
                             ("Forget the whole conversation", [])):
            with self.subTest(option=option):
                self.fresh_memory()
                self.talked("first", "second")
                slow = self.slow_ai()
                self.tell("third")
                slow.wait_for('"third"')
                self.assertTrue(ai._lock.acquire(timeout=1))   # the game doesn't wait for the AI
                ai._lock.release()
                self.memory_menu(option)
                slow.answer('"third"', '{"reply": "answer"}')
                game.worker.wait_all()
                self.assertEqual(self.said(), left + ["third", "answer"])

    def test_changes_while_the_summary_is_made(self):
        def undo_much():
            for _ in range(7):
                self.memory_menu("Undo the last exchange")
        old = [x for n in range(6) for x in ("line %d" % n, "re: line %d" % n)]
        last = ["last", "answer"]
        more = ["more", "more answer"]
        for change, summary, left in (
                (lambda: None, "SUMMARY", (old + last)[-10:]),
                (lambda: self.memory_menu("Undo the last exchange"), "SUMMARY", old[4:]),
                (undo_much, "", []),
                (self.forget, "", [])):
            for failed in (False, True):
                with self.subTest(left=left, failed=failed):
                    self.fresh_memory()
                    self.talked(*["line %d" % n for n in range(6)])
                    slow = self.slow_ai()
                    self.tell("last")
                    slow.answer('"last"', '{"reply": "answer"}')
                    slow.wait_for("Summarize")
                    self.assertTrue(ai._lock.acquire(timeout=1))
                    ai._lock.release()
                    self.assertEqual(self.said(), old + last)  # remembered already
                    change()
                    self.tell("more")
                    slow.answer('"more"', '{"reply": "more answer"}')
                    end = time.time() + 5
                    while "more answer" not in self.said() and time.time() < end:
                        time.sleep(0.005)
                    slow.answer("Summarize", ai.ProviderError("no") if failed else "SUMMARY")
                    game.worker.wait_all()
                    pair = ai.get_pair("7", "1", "2")
                    if failed and summary:                     # as before: only the oldest lines over the limit go
                        summary, left = "", old[2:] + (last if left[-1] == "answer" else [])
                    self.assertEqual((pair["summary"], self.said()), (summary, left + more))
                    self.assertEqual(slow.asked("Summarize"), 1)

    def test_undo_an_exchange_with_only_an_answer(self):
        """SIM-056"""
        self.fresh_memory()
        slow = self.slow_ai()
        self.tell("first")
        slow.answer('"first"', '{"reply": "answer"}')
        game.worker.wait_all()
        g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
        g.SHOWN[-1].press("Tell a joke")
        slow.answer("tells Mia Chen a joke", '{"reply": "Ha!"}')
        game.worker.wait_all()
        self.assertEqual(self.said(), ["first", "answer", "Ha!"])
        undone = self.memory_menu("Undo the last exchange")
        self.assertEqual(self.said(), ["first", "answer"])
        self.assertEqual(self.memory_menu("Undo the last exchange"), undone)
        self.assertEqual(self.said(), [])
        self.assertEqual(self.memory_menu("Undo the last exchange"), "Nothing to undo.")

    # ------------------------------------------------------------ SIM-049: travelling before the answer
    def polls(self):
        return [a for a in g.ALARMS if a.active and a.cb is game._tick]

    def asked(self, text="Hello"):
        """Alex said this to Mia, and the answer isn't there yet."""
        slow = self.slow_ai()
        self.tell(text)
        slow.wait_for('"%s"' % text)
        del g.SHOWN[:], g.BALLOONS[:]
        return slow

    def deliver(self):
        """Time goes by; the player does nothing."""
        end = time.time() + 5
        while game.worker.has_pending() and time.time() < end and self.polls():
            g.run_timers()
            time.sleep(0.01)
        self.assertFalse(game.worker.has_pending(), "the answer never came")
        return [d.body_text() for d in g.SHOWN]

    def finish(self):
        """Nothing may be left for the next test, whatever happened in this one."""
        game.worker.wait_all(3)

    def loaded_again(self, *names):
        """The game makes new objects for the Sims."""
        for name in names or ("ALEX", "MIA"):
            old = getattr(g, name)
            patch = mock.patch.object(g, name, g.FakeSimInfo(old._sid, old.first_name, old.last_name, []))
            patch.start()
            self.addCleanup(patch.stop)

    def test_answer_after_travelling(self):
        self.addCleanup(self.finish)
        game._bubble_movie[0] = True
        for when in ("before", "after"):
            for slot in (7, 0):
                with self.subTest(answered=when, slot=slot):
                    self.fresh_memory()
                    self.play(7)
                    g.load_zone()
                    slow = self.asked()
                    if when == "before":
                        slow.answer('"Hello"', '{"reply": "Hi"}')
                        end = time.time() + 5
                        while game.worker._results.empty() and time.time() < end:
                            time.sleep(0.005)
                    g.save_game(0)
                    g.SAVE_SLOT[0] = slot
                    with mock.patch.object(g.MIA, "sim", None):        # she stayed at home
                        g.load_zone()
                        self.assertEqual(len(self.polls()), 1)
                        slow.answer('"Hello"', '{"reply": "Hi"}')
                        self.assertEqual(self.deliver(), ["Hello", "Hi"])
                    self.assertEqual([b[0] for b in g.BALLOONS], ["Alex"])
                    self.assertEqual(self.polls(), [])
                    self.assertEqual(self.said("7"), ["Hello", "Hi"])
                    del g.SHOWN[:]
                    flows._last_auto[0] = 0                            # and thoughts come again
                    flows.auto_thought()
                    slow.answer("thinking", '{"thought": "Hmm"}')
                    self.assertEqual(self.deliver(), ["Hmm"])

    def test_never_two_timers(self):
        self.addCleanup(self.finish)
        slow = self.asked()
        for stop in (False, True, True, False):
            g.load_zone(alarms_stop=stop)
            self.assertEqual(len(self.polls()), 1)
        with mock.patch.object(sys.modules["alarms"], "cancel_alarm", side_effect=RuntimeError("gone")):
            g.load_zone()
            self.assertEqual(len(self.polls()), 1)
        slow.answer('"Hello"', '{"reply": "Hi"}')
        self.assertEqual(self.deliver(), ["Hello", "Hi"])
        g.load_zone()
        self.assertEqual(self.polls(), [])                             # nothing to wait for

    def test_answer_waits_while_the_game_loads(self):
        self.addCleanup(self.finish)
        slow = self.asked()
        slow.answer('"Hello"', '{"reply": "Hi"}')
        for manager in (lambda: None, lambda: g.types.SimpleNamespace(get_all=lambda: {}.values(), get=lambda i: None)):
            with mock.patch.object(sys.modules["services"], "sim_info_manager", manager):
                for _ in range(5):
                    g.run_timers()
                    time.sleep(0.01)
                self.assertEqual(g.SHOWN, [])
                self.assertTrue(game.worker.has_pending())
        self.assertEqual(self.deliver(), ["Hello", "Hi"])

    def test_answer_when_the_game_cant_list_its_sims(self):
        """An error isn't an empty list: the answer is shown, and the log says it once."""
        def get_all():
            raise RuntimeError("no list today")
        self.addCleanup(self.finish)
        self.addCleanup(lambda: game._sims_noted.clear())
        manager = sys.modules["services"].sim_info_manager()
        manager.get_all = get_all
        before = self.log().count("no list today") if os.path.exists(os.path.join(core.data_dir(), "errors.log")) else 0
        slow = self.asked()
        with mock.patch.object(sys.modules["services"], "sim_info_manager", lambda: manager):
            slow.answer('"Hello"', '{"reply": "Hi"}')
            self.assertEqual(self.deliver(), ["Hello", "Hi"])
        self.assertEqual(self.log().count("no list today"), before + 1)

    def test_thought_of_a_sim_who_was_deleted_meanwhile(self):
        self.addCleanup(self.finish)
        self.fresh_memory()
        self.play(7)
        g.load_zone()
        slow = self.slow_ai()
        flows.show_thought(g.MIA)
        slow.wait_for("thinking")
        del g.SHOWN[:]
        manager = sys.modules["services"].sim_info_manager()
        everyone, get = manager.get_all, manager.get
        manager.get_all = lambda: [s for s in everyone() if s is not g.MIA]
        manager.get = lambda sim_id: None if sim_id == g.MIA.sim_id else get(sim_id)
        with mock.patch.object(sys.modules["services"], "sim_info_manager", lambda: manager), \
                mock.patch.object(core, "log_error") as log:
            slow.answer("thinking", '{"thought": "Hmm"}')
            self.assertEqual(self.deliver(), ["Hmm"])
        self.assertEqual(log.mock_calls, [])

    def test_answer_for_another_save_is_not_shown(self):
        """Another copy of the same game, and another game. The memory stays with the save it was asked in."""
        self.addCleanup(self.finish)
        ask = {"talk": lambda: self.tell("Hello"),
               "text": lambda: (flows.start_text(g.ALEX, g.MIA), g.SHOWN[-1].type_and_ok("Hello")),
               "thought": lambda: flows.show_thought(g.MIA)}
        for kind, begin in ask.items():
            for game_no in (0, 1):
                for answer in ('{"reply": "Hi", "thought": "Hi"}', ai.ProviderError("no")):
                    with self.subTest(kind=kind, game_no=game_no, answer=answer):
                        self.fresh_memory()
                        self.play(7)
                        g.load_zone()
                        slow = self.slow_ai()
                        begin()
                        slow.wait_for("thinking" if kind == "thought" else '"Hello"')
                        self.play(44, game_no=game_no)
                        self.loaded_again()
                        g.load_zone()
                        del g.SHOWN[:], g.BALLOONS[:]
                        slow.answer("thinking" if kind == "thought" else '"Hello"', answer)
                        self.assertEqual(self.deliver(), [])
                        self.assertEqual(g.BALLOONS, [])
                        self.assertIn("another game is loaded: not shown", self.log())
                        if not isinstance(answer, Exception):
                            self.assertEqual(ai.get_thoughts("7", "2") if kind == "thought" else self.said("7"),
                                             ["Hi"] if kind == "thought" else ["Hello", "Hi"])
                        self.assertEqual(self.said("44") + ai.get_thoughts("44", "2"), [])

    def test_answer_when_the_same_save_was_loaded_again(self):
        """The Sims are new objects: the answer belongs to those, so its button works."""
        self.addCleanup(self.finish)
        slow = self.asked()
        self.loaded_again()
        g.load_zone()
        slow.answer('"Hello"', '{"reply": "Hi"}')
        self.assertEqual(self.deliver(), ["Hello", "Hi"])
        self.assertIs(g.SHOWN[-1].owner, g.ALEX)
        self.assertIs(g.SHOWN[-1].icon[1], g.MIA.sim)
        g.SHOWN[-1].press("Reply...")
        self.assert_talk_box()

    def test_answer_after_save_as_and_travelling(self):
        self.addCleanup(self.finish)
        slow = self.asked()
        g.save_game(33)
        g.load_zone()
        slow.answer('"Hello"', '{"reply": "Hi"}')
        self.assertEqual(self.deliver(), ["Hello", "Hi"])

    def test_many_answers_travels_and_loads_in_any_order(self):
        """Shown if the save it was asked in is loaded when it comes; always remembered in that save."""
        import random
        self.addCleanup(self.finish)
        rnd = random.Random(49)
        for turn in range(15):
            self.fresh_memory()
            self.play(7)
            g.load_zone()
            slow, slot, waiting, steps = self.slow_ai(), 7, [], []
            for n in range(12):
                step = rnd.choice(("talk", "text", "travel", "load", "answer", "answer"))
                text = "line %d of %d" % (n, turn)
                if step == "talk":
                    self.tell(text)
                elif step == "text":
                    flows.start_text(g.ALEX, g.MIA)
                    g.SHOWN[-1].type_and_ok(text)
                elif step == "travel":
                    g.save_game(0)
                    g.load_zone(alarms_stop=rnd.random() < 0.5)
                elif step == "load":
                    slot = rnd.choice((7, 44))
                    self.play(slot)
                    self.loaded_again()
                    g.load_zone(alarms_stop=rnd.random() < 0.5)
                if step in ("talk", "text"):
                    slow.wait_for('"%s"' % text)
                    waiting.append((text, slot))
                steps.append((step, slot))
                self.assertEqual(len(self.polls()), 1 if waiting else 0, steps)
                if step == "answer" and waiting:
                    text, asked_in = waiting.pop(rnd.randrange(len(waiting)))
                    slow.answer('"%s"' % text, '{"reply": "re: %s"}' % text)
                    end = time.time() + 5
                    while game.worker._results.empty() and time.time() < end:
                        time.sleep(0.002)
                    g.run_timers()
                    self.assertEqual("re: " + text in [d.body_text() for d in g.SHOWN], asked_in == slot, steps)
                    self.assertIn("re: " + text, self.said(str(asked_in)))
            slow.close()
            self.finish()

    def test_connection_check_is_shown_in_any_save_and_a_bad_callback_stops_nothing(self):
        self.addCleanup(self.finish)
        slow = self.slow_ai()
        game.run_in_background(lambda: {}, lambda resp: 1 / 0)
        flows.check_connection()
        slow.wait_for("")
        self.play(44, game_no=1)
        self.loaded_again()
        g.load_zone()
        del g.SHOWN[:]
        slow.answer("", '{"reply": "Sul sul!"}')
        self.assertIn("Gemini: works", self.deliver()[0])
        self.assertEqual(g.SHOWN[-1].title_text(), "Connection check")

    # ------------------------------------------------------------ SIM-050: other mods in the same menus
    def other_mods(self):
        """Another mod's option in the menu and in the phone; and the game as it was without any mod."""
        menu, phone = g.ScriptObject.__dict__["super_affordances"], g.Sim.potential_phone_interactions
        wrappers = list(interactions._wrapper), list(interactions._phone_wrapper)

        def restore():
            g.ScriptObject.super_affordances, g.Sim.potential_phone_interactions = menu, phone
            interactions._wrapper[:], interactions._phone_wrapper[:] = wrappers
        self.addCleanup(restore)

        def vanilla_menu(cls, inst, context=None):
            return iter((inst if inst is not None else cls)._super_affordances)

        def vanilla_phone(sim, context, **kwargs):
            for affordance in sim._phone_affordances:
                for aop in affordance.potential_interactions(sim, context, **kwargs):
                    yield aop
        g.ScriptObject.super_affordances, g.Sim.potential_phone_interactions = g.flexmethod(vanilla_menu), vanilla_phone
        del interactions._wrapper[:], interactions._phone_wrapper[:]
        interactions.install(), interactions.install_phone()
        return g.flexmethod(vanilla_menu), vanilla_phone

    def wrap(self, name, menu=None, phone=None, careless=False):
        """A mod goes around what is there now, or around menu and phone. careless: it needs a context."""
        menu = menu or g.ScriptObject.__dict__["super_affordances"]
        phone = phone or g.Sim.potential_phone_interactions
        option = type(name, (), {})
        call = g.phone_option("phone_" + name, g.APP_SOCIAL)

        @g.flexmethod
        def super_affordances(cls, inst, context=None):
            if careless and inst is not None:
                context.source
            for affordance in menu.__get__(inst, cls)(context):
                yield affordance
            if inst is not None and inst.is_sim:
                yield option

        def potential_phone_interactions(sim, context, **kwargs):
            if careless:
                context.source
            for aop in phone(sim, context, **kwargs):
                yield aop
            yield g.AffordanceObjectPair(call, sim)
        g.ScriptObject.super_affordances = super_affordances
        g.Sim.potential_phone_interactions = potential_phone_interactions

    def layers(self):
        """How many functions of ours are around the game's, in the menu and in the phone."""
        def count(fn):
            fn = getattr(fn, "__wrapped_method__", fn)
            inside = [c.cell_contents for c in fn.__closure__ or ()]
            return (fn.__module__ == "simulka.interactions") + sum(
                count(f) for f in inside if isinstance(f, (g.flexmethod, type(count))))
        return count(g.ScriptObject.__dict__["super_affordances"]), count(g.Sim.potential_phone_interactions)

    def assert_once(self, mods, ours=True):
        """Our options once, the game's and the mods' own ones in their order."""
        shown = g.pie_menu(g.ALEX, g.MIA)
        mine = [a for a in shown if a in interactions._classes]
        self.assertEqual([a.__name__ for a in shown if a not in mine], ["VanillaSocial"] + mods)
        self.assertEqual(len(mine), 5 if ours else 0)
        if ours:
            self.assertEqual(self.seen(g.MIA), {"Simulka AI": self.ON_OTHERS})
        context = g.InteractionContext(g.ALEX.sim, g.InteractionSource.PIE_MENU)
        calls = [a.affordance.__name__ for a in g.ALEX.sim.potential_phone_interactions(context)]
        self.assertEqual(calls.count("SimulkaText"), 1 if ours else 0)
        self.assertEqual([c for c in calls if c != "SimulkaText"],
                         [a.__name__ for a in g.Sim._phone_affordances] + ["phone_" + m for m in mods])
        self.assertEqual(self.TEXT in g.phone(g.ALEX)["phone_Social"], ours)

    def test_another_mod_wraps_once_after_us(self):
        """Ours goes around it after the next loading screen, and stays there."""
        self.other_mods()
        self.wrap("Other")
        for layers in (1, 2, 2, 2):
            self.assert_once(["Other"])
            self.assertEqual(self.layers(), (layers, layers))
            g.load_zone()

    def test_another_mod_wraps_after_each_loading_screen(self):
        for first in (True, False):
            with self.subTest(before_ours=first):
                self.other_mods()
                mods = []
                for n in range(4):
                    for step in ((lambda: self.wrap("Mod%d" % n), g.load_zone) if first else
                                 (g.load_zone, lambda: self.wrap("Mod%d" % n))):
                        step()
                    mods.append("Mod%d" % n)
                    self.assert_once(mods)
                    layers = n + 2 if first else n + 1                 # one for each time it was around ours
                    self.assertEqual(self.layers(), (layers, layers))

    def test_many_layers(self):
        """A long evening with a mod that wraps after each loading screen: still right, and not slow."""
        self.other_mods()
        mods = ["Mod%d" % n for n in range(100)]
        for name in mods:
            self.wrap(name)
            g.load_zone()
        self.assertEqual(self.layers(), (101, 101))
        start = time.time()
        self.assert_once(mods)
        self.assertLess(time.time() - start, 3)

    def test_many_layers_around_an_error(self):
        """The game's function fails with a TypeError: each layer hands it on, and doesn't ask again."""
        self.other_mods()
        asked = []

        def broken(sim, context=None):
            asked.append(sim)
            if len(asked) > 1:
                raise RuntimeError("asked again")      # or this test would never end
            raise TypeError("broken")

        def plain(below):
            return lambda sim, context=None: below.__get__(sim, type(sim))(context)
        g.ScriptObject.super_affordances = broken
        for _ in range(100):
            interactions.install()
            g.ScriptObject.super_affordances = plain(g.ScriptObject.__dict__["super_affordances"])
        interactions.install()
        with self.assertRaisesRegex(TypeError, "broken"):
            g.pie_menu(g.ALEX, g.MIA)
        self.assertEqual(len(asked), 1)

    def test_installing_asks_nobody(self):
        """SIM-050: a loading screen calls neither the game's functions nor another mod's."""
        self.other_mods()
        asked = []

        def change(call, key, context):
            asked.append(key)
            return call()
        for _ in range(3):
            self.wrap_oddly(change)
            g.load_zone()
            g.load_zone()
        self.assertEqual(asked, [])
        self.assert_once([])
        self.assertNotEqual(asked, [])

    def test_another_mod_that_needs_a_click(self):
        """It fails without a real click: our options are there, once."""
        self.other_mods()
        self.wrap("Other", careless=True)
        for _ in range(4):
            g.load_zone()
            self.assert_once(["Other"])
            self.assertEqual(self.layers(), (2, 2))

    def test_another_mod_replaces_the_functions(self):
        menu, phone = self.other_mods()
        for _ in range(3):
            self.wrap("Other", menu, phone)
            self.assert_once(["Other"], ours=False)
            g.load_zone()
            self.assert_once(["Other"])
            self.assertEqual(self.layers(), (1, 1))
            g.load_zone()
            self.assert_once(["Other"])

    def wrap_oddly(self, change):
        """A mod that adds nothing, but hands on what is there in its own way: change(call, key, context)."""
        menu, phone = g.ScriptObject.__dict__["super_affordances"], g.Sim.potential_phone_interactions

        @g.flexmethod
        def super_affordances(cls, inst, context=None):
            return change(lambda: menu.__get__(inst, cls)(context), ("menu", inst or cls), context)

        def potential_phone_interactions(sim, context, **kwargs):
            return change(lambda: phone(sim, context, **kwargs), ("phone", sim), context)
        g.ScriptObject.super_affordances = super_affordances
        g.Sim.potential_phone_interactions = potential_phone_interactions

    def test_other_mods_with_odd_ways(self):
        def fails_at_the_end(call, key, context):
            for x in call():
                yield x
            context.source
        for name, change in (("generator", lambda call, key, context: (x for x in call())),
                             ("list", lambda call, key, context: list(call())),
                             ("nothing without a click", lambda call, key, context: call() if context else ()),
                             ("None without a click", lambda call, key, context: call() if context else None),
                             ("fails at the end", fails_at_the_end)):
            for again in (False, True):
                with self.subTest(name, again=again):
                    self.other_mods()
                    self.wrap_oddly(change)
                    for _ in range(4):
                        g.load_zone()
                        self.assert_once([])
                        if again:
                            self.wrap_oddly(change)
                            self.assert_once([])

    def test_another_mod_that_remembers_the_options(self):
        """It asks once for each Sim and keeps the answer: the game's own options must be in it."""
        self.other_mods()
        kept = {}

        def change(call, key, context):
            if key not in kept:
                kept[key] = tuple(call())
            return kept[key]
        self.wrap_oddly(change)
        for _ in range(3):
            g.load_zone()
            self.assert_once([])
            self.assertIn(g.VanillaSocial, g.pie_menu(g.ALEX, g.ALEX))

    def test_menu_when_nobody_is_played_while_loading(self):
        self.other_mods()
        self.wrap("Other")
        with mock.patch.object(g.ALEX, "sim", None):
            g.load_zone()
            g.load_zone()
        self.assert_once(["Other"])

    def test_layers_on_everything_you_can_click(self):
        """Your own Sim, a pet and things, with a mod that wraps after each loading screen."""
        self.other_mods()
        chair, mods = g.GameObject(), []
        for n in range(4):
            mods.append("Mod%d" % n)
            self.wrap(mods[-1])
            g.load_zone()
            self.assert_once(mods)
            self.assertEqual(self.seen(g.ALEX), {"Simulka AI": self.ON_YOURSELF})
            self.assertEqual(self.seen(g.DOG), {})
            self.assertEqual(list(chair.super_affordances()), [g.VanillaSocial])
            self.assertEqual(list(g.Sim.super_affordances()), [g.VanillaSocial])

    def test_another_mod_uses_another_kind_of_function(self):
        """A plain function, a class method or a prepared one in the place of the game's."""
        def plain(sim, context=None):
            return [g.VanillaSocial]
        for kind in (plain, classmethod(plain), functools.partialmethod(plain)):
            with self.subTest(kind=type(kind).__name__):
                self.other_mods()
                g.ScriptObject.super_affordances = kind
                for _ in range(3):
                    g.load_zone()
                    self.assert_once([])
                    self.assertEqual(list(g.Sim.super_affordances()), [g.VanillaSocial])

    def test_the_error_of_another_mod_keeps_its_own_words(self):
        """Or its author looks for the mistake in the wrong place."""
        def broken(cls, inst, context=None):
            raise TypeError("the other mod's mistake")
        self.other_mods()
        g.ScriptObject.super_affordances = g.flexmethod(broken)
        g.load_zone()
        for target in (g.MIA.sim, g.GameObject()):
            with self.assertRaisesRegex(TypeError, "the other mod's mistake"):
                list(target.super_affordances())

    def test_answer_when_both_sims_were_deleted_meanwhile(self):
        """In the same save it's shown; in another one it isn't."""
        self.addCleanup(self.finish)
        for slot, shown in ((7, ["Hello", "Hi"]), (44, [])):
            for kind in ("talk", "text"):
                with self.subTest(slot=slot, kind=kind):
                    self.fresh_memory()
                    self.play(7)
                    g.load_zone()
                    if kind == "talk":
                        slow = self.asked()
                    else:
                        slow = self.slow_ai()
                        flows.start_text(g.ALEX, g.MIA)
                        g.SHOWN[-1].type_and_ok("Hello")
                        slow.wait_for('"Hello"')
                        del g.SHOWN[:]
                    manager = sys.modules["services"].sim_info_manager()
                    manager.get_all, manager.get = lambda: [g.BELLA, g.DOG], lambda sim_id: None
                    self.play(slot)
                    with mock.patch.object(sys.modules["services"], "sim_info_manager", lambda: manager):
                        g.load_zone()
                        slow.answer('"Hello"', '{"reply": "Hi"}')
                        self.assertEqual(self.deliver(), shown)
                    self.assertEqual(self.said("7"), ["Hello", "Hi"])

    # ------------------------------------------------------------ SIM-048: forgotten stays forgotten
    def test_forgotten_only_memory_stays_forgotten(self):
        """Another save of the same game still has it. New game, "Save As", autosave, travel, moving house."""
        for start in (0, 31):
            with self.subTest(start=start):
                self.fresh_memory()
                self.play(start)
                self.talked("secret")
                g.save_game(31, auto_save_slot=90)
                g.save_game(40)                                # an older save, not touched any more
                g.save_game(31)
                self.assertEqual(self.forget(), "Memory cleared.")
                self.assertEqual(self.forget(), "There was nothing to forget.")
                self.assertEqual(self.said(), [])
                self.restart()
                self.play(31)
                self.assertEqual(self.said(), [])
                self.assertEqual(self.said("90"), ["secret", "re: secret"])   # not saved over yet
                g.save_game(31, auto_save_slot=90)
                g.save_game(0)                                 # travel, then a new house
                g.load_zone()
                self.play(0, household=99)
                self.assertEqual(self.said(), [])
                g.save_game(32)
                for slot in (31, 32, 90):
                    self.restart()
                    self.play(slot, household=99)
                    self.assertEqual(self.said(), [], slot)
                    self.assertEqual(ai.recent_talks(str(slot), "2"), [])
                self.restart()
                self.play(40)
                self.assertEqual(self.said(), ["secret", "re: secret"])

    def test_forgotten_in_a_new_game_that_was_never_saved(self):
        self.fresh_memory()
        self.play(0)
        self.talked("secret")
        self.forget()
        g.save_game(31, auto_save_slot=90)
        for slot in (31, 90):
            self.restart()
            self.play(slot)
            self.assertEqual(self.said(), [])

    def test_late_copy_after_forget(self):
        """The slot still waits for its memory: Forget counts for what comes later too."""
        self.fresh_memory()
        self.play(31)
        self.talked("secret")
        with Held(os.path.join("save_31", "pair_1_2.json")):
            g.save_game(32)
            self.assertEqual(self.forget(), "Memory cleared.")
            self.talked("after")
        self.assertEqual(self.said(), ["after", "re: after"])
        self.assertFalse(ai.is_incomplete("32"))
        self.restart()
        self.play(31)
        self.assertEqual(self.said(), ["secret", "re: secret"])

    def test_forget_in_a_slot_that_another_one_still_has_to_copy(self):
        """The autosave was made before the Forget, so it keeps the conversation."""
        self.fresh_memory()
        self.play(31)
        self.note("a note")
        self.talked("secret")
        with Held(os.path.join("save_31", "notes.json")):
            g.save_game(31, auto_save_slot=90)
            self.assertEqual(self.forget(), "Memory cleared.")
            self.assertEqual(self.said(), [])
        self.assertIn("- a note", self.notes())
        self.assertEqual(self.said(), [])
        self.assertEqual(self.said("90"), ["secret", "re: secret"])
        self.assertFalse([n for n in os.listdir(self.folder("")) if "." in n and n != "recover.json"])

    def test_forget_while_the_file_is_held(self):
        from simulka import texts
        for language, told in (("English", "Nothing is lost"), ("Russian", "Ничего не потеряно")):
            for kind in ("read", "replace"):
                with self.subTest(language=language, kind=kind):
                    self.fresh_memory()
                    self.talked("secret")
                    settings.set_value("language", language)
                    g.click(g.ALEX, g.MIA, texts.t("menu_memory").replace(": ", " > "))
                    g.SHOWN[-1].press(texts.t("forget"))
                    with Held("pair_1_2.json", kinds=(kind,)):
                        g.SHOWN[-1].ok()
                    self.assertIn(told, g.SHOWN[-1].body_text())
                    self.assertEqual(self.said(), ["secret", "re: secret"])

    def test_many_answers_and_summaries_at_once(self):
        """Real threads: every line is in the memory once, in the summary or in the log."""
        import json
        import re
        with open(settings.path(), "w", encoding="utf-8") as fh:
            fh.write(fake_ai.settings_text(self.port, groq="", ollama="no", extra="memory_lines = 12\n"))

        def words(text):
            return re.findall(r"\b[mr]\d+\b", text)

        def answer(prov, messages, *args, **kwargs):
            text = messages[-1]["content"]
            time.sleep(0.002)
            if "Earlier summary:" in text:
                return "They said " + " ".join(words(text.split("Earlier summary:")[1]))
            return json.dumps({"reply": "r" + re.search(r'NOW .*"m(\d+)"', text).group(1)})
        with mock.patch.object(ai, "call_provider", answer):
            for _ in range(3):
                self.fresh_memory()
                for n in range(30):
                    self.tell("m%d" % n, *((g.ALEX, g.MIA) if n % 2 else (g.MIA, g.ALEX)))
                game.worker.wait_all()
                pair = ai.get_pair("7", "1", "2")
                self.assertTrue(pair["summary"])
                self.assertEqual(sorted(words(pair["summary"]) + self.said()),
                                 sorted(who + str(n) for n in range(30) for who in "mr"))

    def test_forget_cut_short_by_a_crash(self):
        """The game stops at any file step of Forget: the conversation is whole or gone, the rest is still there."""
        class Crash(BaseException):
            pass
        for scene in ("usual", "another slot still copies it", "still waiting for its copy"):
            for step in range(20):
                with self.subTest(scene=scene, step=step):
                    self.fresh_memory()
                    self.play(31)
                    self.note("a note")
                    self.talked("secret")
                    ai.put_pair("31", "1", "3", {"summary": "Bella", "log": []})
                    slot = "31"
                    if scene != "usual":
                        with Held(os.path.join("save_31", "notes.json")):
                            g.save_game(32)
                        slot = "32" if scene.startswith("still") else "31"
                    real, count = {k: getattr(os, k) for k in ("replace", "rename", "remove")}, []

                    def crashing(name):
                        def run(*args, **kwargs):
                            count.append(name)
                            if len(count) > step:
                                raise Crash()
                            return real[name](*args, **kwargs)
                        return run
                    crashed = False
                    with mock.patch.multiple(os, **{k: crashing(k) for k in real}):
                        try:
                            self.assertTrue(ai.reset_pair(slot, "1", "2"))
                        except Crash:
                            crashed = True
                    self.restart()
                    self.play(int(slot))
                    self.assertIn("- a note", self.notes())
                    self.assertEqual(ai.get_pair(slot, "1", "3")["summary"], "Bella")
                    self.assertIn(self.said(), [["secret", "re: secret"]] if crashed else [[]])
                if not crashed:
                    break
            self.assertFalse(crashed)

    def test_old_folder_that_comes_back_after_a_forget(self):
        """It couldn't be read before: only what wasn't forgotten comes back."""
        self.fresh_memory()
        old = {"summary": "They met.", "log": [{"who": "Alex Rivera", "text": "old", "t": 100}]}
        ai.put_pair("31_replaced", "1", "2", old)
        ai.put_pair("31_replaced", "1", "3", old)
        ai.add_note("31_replaced", "2", "pushed aside")
        self.play(31)
        with Held("save_31_replaced"):
            self.talked("secret")
            self.assertEqual(self.forget(), "Memory cleared.")
            self.talked("after")
        self.restart()
        self.assertIn("- pushed aside", self.notes())
        self.assertEqual(self.said(), ["after", "re: after"])
        self.assertFalse(ai.get_pair("31", "1", "2")["summary"])
        self.assertEqual(ai.get_pair("31", "1", "3"), old)

    def test_code_and_a_held_counter_dont_reach_the_player(self):
        """SIM-053, SIM-054"""
        self.addCleanup(fake_ai.EMPTY.clear)
        fake_ai.EMPTY["gemini"] = ['say:Hi Alex! {"reply": "Hel']
        with Held("usage.json"):
            g.click(g.ALEX, g.MIA, "Simulka AI > Quick Chat...")
            g.SHOWN[-1].press("Flirt")
            self.wait_for_dialog(3)
            g.COMMANDS["chat.status"](_connection=1)
        self.assertEqual(g.SHOWN[2].body_text(), "Reply from gemini\n(Mia wants to laugh)")
        self.assertIn("used today: 1", "\n".join(g.OUTPUT))

    # ------------------------------------------------------------ console backup
    def test_console_backup(self):
        for name in ("chat", "chat.joke", "chat.settings", "chat.status", "chat.test", "chat.menu", "chat.help"):
            self.assertIn(name, g.COMMANDS)
        g.COMMANDS["chat"]("Mia", "Hello", "there", _connection=1)
        self.wait_for_dialog(2)
        self.assertEqual([d.title_text() for d in g.SHOWN], ["Alex Rivera", "Mia Chen"])
        self.assertEqual(g.SHOWN[0].body_text(), "Hello there")
        g.COMMANDS["chat.status"](_connection=1)
        joined = "\n".join(g.OUTPUT)
        self.assertIn("secure connections: ok", joined)
        self.assertIn("Menu installed: yes", joined)

    def test_version_shown_once_after_install_and_in_settings(self):
        from simulka import core, version
        vfile = os.path.join(core.data_dir(), "version.txt")
        self.assertEqual(open(vfile).read(), version.label())   # the first load announced it
        os.remove(vfile)
        g.load_zone()
        notice = g.SHOWN[-1]
        self.assertEqual(notice.body_text(), "Simulka AI %s is ready. Click a Sim to chat." % version.VERSION)
        self.assertEqual(notice.title_text(), "Simulka AI")
        count = len(g.SHOWN)
        g.load_zone()                                            # same version: no second notice
        self.assertEqual(len(g.SHOWN), count)
        g.click(g.ALEX, g.ALEX, "Simulka AI > Settings...")
        self.assertIn("Simulka AI version " + version.VERSION, g.SHOWN[-1].body_text())
        g.SHOWN[-1].press("Check connection")
        check = self.wait_for_dialog(len(g.SHOWN) + 1)
        self.assertIn("Simulka AI " + version.VERSION, check.body_text())
        core.log_error("test line")
        with open(os.path.join(core.data_dir(), "errors.log"), encoding="utf-8") as fh:
            self.assertIn("[v%s] test line" % version.VERSION, fh.read())

    def test_settings_file_created_on_load(self):
        self.assertTrue(os.path.exists(os.path.join(core.data_dir(), "Simulka_Settings.txt")))


if __name__ == "__main__":
    unittest.main()
