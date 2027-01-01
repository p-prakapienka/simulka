"""Build the player download: dist/Simulka_v<version>.zip

The version comes from mod/simulka/version.py: raise it for every download.
The folder and .ts4script names never change, so a new version simply replaces
the old folder in Mods.

    Simulka_v<version>.zip
      Simulka/                    <- players copy this folder into Mods
        Simulka.ts4script
        Simulka_UI.package        <- bubbles above Sims' heads (see ui/README.md)
        Simulka_Menu.package      <- the "Simulka AI" group in the menu (made by menu_package.py)
      INSTALL_EN.html
      INSTALL_RU.html

The .ts4script holds the simulka package compiled to .pyc by Python 3.7
(the game's Python; the game ignores .py files and other .pyc versions)
plus cacert.pem and rucacert.pem. Source code and tests are never put into the player download.

    python tools/build_mod.py --py37 path/to/python3.7 [--build "build 12, 2026-12-17"]

--build sets the build label players see next to the version (default: date and time).
"""
import argparse
import ast
import os
import shutil
import struct
import subprocess
import sys
import re
import tempfile
import time
import zipfile

import menu_package

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "mod", "simulka")
DIST = os.path.join(ROOT, "dist")
DOCS = os.path.join(ROOT, "docs")
UI_PACKAGE = os.path.join(ROOT, "ui", "Simulka_UI.package")


def read_version():
    with open(os.path.join(PKG, "version.py"), encoding="utf-8") as fh:
        m = re.search(r'^VERSION = "([0-9][0-9.]*)"$', fh.read(), re.M)
    if not m:
        raise SystemExit("VERSION not found in mod/simulka/version.py")
    return m.group(1)


VERSION = read_version()
BUILD = time.strftime("%Y-%m-%d %H:%M")


def check_py37_syntax():
    for name in sorted(os.listdir(PKG)):
        if name.endswith(".py"):
            path = os.path.join(PKG, name)
            with open(path, encoding="utf-8") as fh:
                if sys.version_info >= (3, 8):
                    ast.parse(fh.read(), filename=path, feature_version=(3, 7))
                else:  # running on 3.7 itself: a plain parse is the real check
                    ast.parse(fh.read(), filename=path)


PY37_MAGIC = b"B\r\r\n"  # importlib.util.MAGIC_NUMBER of Python 3.7


def build_script(out_path, py37):
    tmp = tempfile.mkdtemp()
    try:
        src = os.path.join(tmp, "simulka")
        shutil.copytree(PKG, src, ignore=shutil.ignore_patterns("__pycache__"))
        vfile = os.path.join(src, "version.py")
        with open(vfile, encoding="utf-8") as fh:
            text = fh.read()
        with open(vfile, "w", encoding="utf-8") as fh:
            fh.write(text.replace('BUILD = "dev"', 'BUILD = "%s"' % BUILD))
        subprocess.check_call([py37, "-m", "compileall", "-b", "-q", src])
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            # no zf.comment: Python 3.7's zip importer (the game's) refuses zips with a comment
            for name in sorted(os.listdir(src)):
                full = os.path.join(src, name)
                if name.endswith(".pyc"):
                    with open(full, "rb") as fh:
                        if fh.read(4) != PY37_MAGIC:
                            raise SystemExit("%s is not Python 3.7 bytecode: the game would skip it" % name)
                elif name not in ("cacert.pem", "rucacert.pem"):
                    continue
                zf.write(full, "simulka/" + name)
    finally:
        shutil.rmtree(tmp)


def package_keys(data):
    """[(type, group, instance)] of a .package; None if its header or index is wrong.
    A wrong DBPF header (index size at byte 44) stops the game from starting at all."""
    count, index_size, index_pos = (struct.unpack_from("<I", data, o)[0] for o in (36, 44, 64))
    if (data[:4] != b"DBPF" or index_size != 4 + 32 * count or index_pos + index_size > len(data)
            or data[index_pos:index_pos + 4] != bytes(4)):
        return None
    keys = []
    for n in range(count):
        t, g, hi, lo, pos, size = struct.unpack_from("<6I", data, index_pos + 4 + 32 * n)
        if pos < 96 or pos + (size & 0x7FFFFFFF) > len(data):
            return None
        keys.append((t, g, hi << 32 | lo))
    return keys


def check_ui_package(path):
    """The bubble movie: one GFX resource overriding the game's ObjectBoundElements movie."""
    with open(path, "rb") as fh:
        data = fh.read()
    if package_keys(data) != [(0x62ECC59A, 0, 0x499F6A94F677B6C7)]:
        raise SystemExit("ui/Simulka_UI.package doesn't look like the bubble movie package")


def check_menu_package(data):
    """The menu group: tuning, SimData and string tables must all be there, or the menu breaks."""
    if package_keys(data) != [r[:3] for r in menu_package.resources()]:
        raise SystemExit("Simulka_Menu.package came out wrong")


def check_game_can_load(script, py37):
    """Load the package from the .ts4script with Python 3.7's own zip importer, like the game."""
    code = ("import sys, zipimport; z = zipimport.zipimporter(sys.argv[1]); "
            "assert z.find_module('simulka') is not None; "
            "print('ok')")
    try:
        out = subprocess.check_output([py37, "-I", "-c", code, script], stderr=subprocess.STDOUT)
    except subprocess.CalledProcessError as e:
        raise SystemExit("Python 3.7 can't import the .ts4script: %s" % e.output.decode(errors="replace"))
    if out.strip() != b"ok":
        raise SystemExit("unexpected check output: %r" % out)


def embed_flag(pandoc):
    """--embed-resources since pandoc 2.19; older pandoc (e.g. Debian 12's) only has --self-contained."""
    help_text = subprocess.check_output([pandoc, "--help"]).decode(errors="replace")
    return "--embed-resources" if "--embed-resources" in help_text else "--self-contained"


def build_guides(out_dir):
    pandoc = shutil.which("pandoc")
    if not pandoc:
        raise SystemExit("pandoc is needed to build the HTML guides")
    for lang in ("EN", "RU"):
        with open(os.path.join(DOCS, "INSTALL_%s.md" % lang), encoding="utf-8") as fh:
            text = fh.read().replace("{{VERSION}}", VERSION)
        src = os.path.join(out_dir, "INSTALL_%s.md" % lang)
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(text)
        dst = os.path.join(out_dir, "INSTALL_%s.html" % lang)
        subprocess.check_call([pandoc, src, "-s", embed_flag(pandoc),
                               "--css", os.path.join(DOCS, "guide.css"), "-o", dst])
        os.remove(src)


def build(py37):
    check_py37_syntax()
    shutil.rmtree(DIST, ignore_errors=True)
    stage = os.path.join(DIST, "stage")
    mod_out = os.path.join(stage, "Simulka")
    os.makedirs(mod_out)
    script = os.path.join(mod_out, "Simulka.ts4script")
    build_script(script, py37)
    check_game_can_load(script, py37)
    check_ui_package(UI_PACKAGE)
    shutil.copy2(UI_PACKAGE, os.path.join(mod_out, "Simulka_UI.package"))
    menu = menu_package.package()
    check_menu_package(menu)
    with open(os.path.join(mod_out, "Simulka_Menu.package"), "wb") as fh:
        fh.write(menu)
    # No settings file in the download: the mod creates it on first start, and an update
    # copied over the old folder then keeps the player's keys.
    build_guides(stage)
    archive = os.path.join(DIST, "Simulka_v%s.zip" % VERSION)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for folder, _, files in os.walk(stage):
            for f in sorted(files):
                full = os.path.join(folder, f)
                zf.write(full, os.path.relpath(full, stage))
    shutil.rmtree(stage)
    print("built", archive, "- version", VERSION, BUILD)
    return archive


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--py37", required=True,
                    help="path to a Python 3.7 interpreter (the game only loads 3.7 .pyc files)")
    ap.add_argument("--build", help="build label shown next to the version (default: date and time)")
    args = ap.parse_args()
    if args.build:
        if '"' in args.build or "\\" in args.build:
            raise SystemExit("--build may not contain quotes or backslashes")
        BUILD = args.build
    build(args.py37)
