"""Simulka AI version. Raise VERSION for every download you hand out.
BUILD is filled in by tools/build_mod.py: on GitHub "build <run>, <commit>, <date>",
locally the date and time of the build."""
VERSION = "0.13.1"
BUILD = "dev"


def label():
    return VERSION if BUILD == "dev" else "%s (%s)" % (VERSION, BUILD)
