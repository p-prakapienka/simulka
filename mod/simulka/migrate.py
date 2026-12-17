# Simulka used to be called SimChatter. On the first start, bring the player's
# settings (AI keys, language) and their Sims' memories over from the old folder.
# The old folder is only read, never changed.
# Python 3.7 compatible (The Sims 4's Python).
import os
import shutil

from simulka import core

OLD_FOLDER = "SimChatter"
OLD_SCRIPT = "SimChatter.ts4script"
OLD_SETTINGS = "SimChatter_Settings.txt"
OLD_DATA = "SimChatterData"
NEW_SETTINGS = "Simulka_Settings.txt"
SKIP = ("errors.log", "version.txt")
MARKER = "moved_from_simchatter.txt"


def _mods_dir():
    return os.path.dirname(core.mod_dir())


def old_dir():
    return os.path.join(_mods_dir(), OLD_FOLDER)


def old_mod_still_installed():
    return (os.path.exists(os.path.join(old_dir(), OLD_SCRIPT)) or
            os.path.exists(os.path.join(_mods_dir(), OLD_SCRIPT)))


def _merge(src, dst):
    """Copy files from src into dst, never overwriting what Simulka already has."""
    for root, _, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target = dst if rel == "." else os.path.join(dst, rel)
        for name in files:
            if rel == "." and name in SKIP:
                continue
            to = os.path.join(target, name)
            if not os.path.exists(to):
                if not os.path.isdir(target):
                    os.makedirs(target)
                shutil.copyfile(os.path.join(root, name), to)


def run():
    """Returns True if something was brought over from SimChatter."""
    new_settings = os.path.join(core.data_dir(), NEW_SETTINGS)
    old_settings = os.path.join(old_dir(), OLD_SETTINGS)
    if os.path.exists(new_settings) or not os.path.exists(old_settings):
        return False
    shutil.copyfile(old_settings, new_settings)
    old_data = os.path.join(old_dir(), OLD_DATA)
    if os.path.isdir(old_data):
        _merge(old_data, core.data_dir())
    with open(os.path.join(core.data_dir(), MARKER), "w", encoding="utf-8") as fh:
        fh.write("Settings and memories were copied from Mods/SimChatter.\n")
    core.log_error("copied settings and memories from the old SimChatter folder")
    return True


def take_notice(marker_name=MARKER):
    """True once after a move, so the player is told about it."""
    marker = os.path.join(core.data_dir(), marker_name)
    flag = marker + ".shown"
    if os.path.exists(marker) and not os.path.exists(flag):
        with open(flag, "w", encoding="utf-8") as fh:
            fh.write("shown\n")
        return True
    return False
