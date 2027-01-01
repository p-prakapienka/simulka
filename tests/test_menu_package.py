# -*- coding: utf-8 -*-
"""Simulka_Menu.package, read back from its bytes the way the game reads it (SIM-057)."""
import os
import struct
import sys
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ElementTree
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for folder in ("mod", "tests", "tools"):
    sys.path.insert(0, os.path.join(ROOT, folder))
os.environ.setdefault("SIMULKA_MOD_DIR", tempfile.mkdtemp())

import fake_game as g  # noqa: E402
import build_mod  # noqa: E402
try:
    import menu_package  # noqa: E402
except ImportError:     # the code before SIM-057: each test then fails by itself, not the whole file
    menu_package = None

TUNING, SIMDATA, STRINGS = 0x03E9D964, 0x545AC67A, 0x220557DA


class MenuPackageTests(unittest.TestCase):
    def setUp(self):
        # not at the top: test_mod_with_fake_game.py loads the mod afresh, and it must hook the game once
        global interactions, texts
        from simulka import interactions, texts
        self.data = menu_package.package()
        self.resources = g.package_resources(self.data)

    def test_ids(self):
        """The mod looks for the groups the package holds, and nothing else has those ids."""
        ids = list(interactions.GROUPS.values())
        self.assertEqual(interactions.GROUPS, {lang: menu_package.group_id(lang) for lang in menu_package.GROUPS})
        options = [c.guid64 for c in interactions._build_classes() + interactions._phone_class]
        self.assertEqual(len(set(ids + options)), len(ids) + len(options))
        for i in ids:
            self.assertTrue(1 << 63 <= i < 1 << 64)
        self.assertEqual({t for t, _, _ in self.resources}, {TUNING, SIMDATA, STRINGS})
        self.assertEqual(sorted(i for t, group, i in self.resources if (t, group) == (TUNING, 0)), sorted(ids))
        self.assertEqual(sorted(i for t, group, i in self.resources if (t, group) == (SIMDATA, 0x00E9D967)),
                         sorted(ids))

    def test_tuning_and_simdata_say_the_same(self):
        for lang, group in interactions.GROUPS.items():
            root = ElementTree.fromstring(self.resources[TUNING, 0, group])
            tuned = {t.get("n"): t.text for t in root}
            name, schema, schema_hash, row = g.read_simdata(self.resources[SIMDATA, 0x00E9D967, group])
            self.assertEqual((root.get("s"), root.get("n"), root.get("i")), (str(group), name, "pie_menu_category"))
            self.assertEqual((schema, schema_hash), ("PieMenuCategory", 0xE2EAA141))
            self.assertEqual(row, {"_collapsible": False, "_display_name": int(tuned["_display_name"], 16),
                                   "_display_priority": int(tuned["_display_priority"]), "_icon": (0, 0, 0),
                                   "_parent": 0, "_special_category": 0, "always_show_disabled_interactions": False,
                                   "mood_overrides": (-0x80000000, 0)})
            self.assertEqual(tuned["_collapsible"], "False")

    def test_every_language_of_the_game_has_both_names(self):
        tables = {i >> 56: g.read_strings(d) for (t, _, i), d in self.resources.items() if t == STRINGS}
        self.assertEqual(sorted(tables), [0, 1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 13, 14, 15, 17, 18, 19, 21])
        self.assertEqual(len({i & (1 << 56) - 1 for t, _, i in self.resources if t == STRINGS}), 1)
        names = {menu_package.string_key("en"): texts.EN["name"], menu_package.string_key("ru"): texts.RU["name"]}
        self.assertEqual(len(names), 2)
        for table in tables.values():
            self.assertEqual(table, names)

    def test_option_names_start_with_the_name_of_the_group(self):
        """The group's name is cut off them; a name that starts differently would stay long."""
        for table in (texts.EN, texts.RU):
            for cls in interactions._build_classes():
                self.assertTrue(table[cls.MENU_KEY].startswith(table["name"] + ": "))

    def test_same_bytes_every_time(self):
        self.assertEqual(menu_package.package(), self.data)

    def test_the_build_checks_the_file(self):
        build_mod.check_ui_package(build_mod.UI_PACKAGE)
        build_mod.check_menu_package(self.data)
        wrong_size = bytearray(self.data)
        struct.pack_into("<I", wrong_size, 44, 0)
        for wrong in (bytes(wrong_size), self.data[:-32], b"XXXX" + self.data[4:]):
            with self.assertRaises(SystemExit):
                build_mod.check_menu_package(wrong)
        with mock.patch.object(menu_package, "resources", return_value=menu_package.resources()[1:]):
            no_tuning = menu_package.package()
        with self.assertRaises(SystemExit):
            build_mod.check_menu_package(no_tuning)

    def test_the_download_has_it(self):
        with tempfile.TemporaryDirectory() as dist, \
                mock.patch.object(build_mod, "DIST", os.path.join(dist, "dist")), \
                mock.patch.object(build_mod, "build_script", lambda out, py37: open(out, "wb").close()), \
                mock.patch.object(build_mod, "check_game_can_load"), \
                mock.patch.object(build_mod, "build_guides"), mock.patch("builtins.print"):
            with zipfile.ZipFile(build_mod.build("no python 3.7 needed here")) as zf:
                self.assertEqual(sorted(zf.namelist()), ["Simulka/Simulka.ts4script", "Simulka/Simulka_Menu.package",
                                                         "Simulka/Simulka_UI.package"])
                self.assertEqual(zf.read("Simulka/Simulka_Menu.package"), self.data)
                with open(build_mod.UI_PACKAGE, "rb") as fh:
                    self.assertEqual(zf.read("Simulka/Simulka_UI.package"), fh.read())


if __name__ == "__main__":
    unittest.main()
