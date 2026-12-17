"""Simulka version. Raise VERSION for every download you hand out.
BUILD is filled in by tools/build_mod.py (date and time of the build)."""
VERSION = "0.10.0"
BUILD = "dev"


def label():
    return VERSION if BUILD == "dev" else "%s (%s)" % (VERSION, BUILD)
