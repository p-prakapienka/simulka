"""Make Simulka_Menu.package: the "Simulka AI" group in the menu you get when you click a Sim.

The game's interface looks a menu group up in its own data, so a group made in Python alone isn't
enough. The package holds two groups, one for each language of the mod (mod/simulka/interactions.py
picks one when the menu is built). Each group is:

    tuning (XML)   what the game's Python reads
    SimData        the same values for the interface; a group without it breaks the menu
    string tables  one for each language of the game, all with both names

build_mod.py puts the package into the player download. To look at one: python tools/menu_package.py out.package
Runs on Python 3.7 and needs nothing else.
"""
import struct
import sys
import zlib

# language of the mod: (tuning name, what the player sees). Never change a tuning name: the ids come from it.
GROUPS = {
    "en": ("Simulka_PieMenuCategory_EN", "Simulka AI"),
    "ru": ("Simulka_PieMenuCategory_RU", "Симулька AI"),
}

TUNING, SIMDATA, STRINGS = 0x03E9D964, 0x545AC67A, 0x220557DA     # resource types
SIMDATA_GROUP = 0x00E9D967      # SimData of a PieMenuCategory
# English, Chinese (2), Czech, Danish, Dutch, Finnish, French, German, Italian, Japanese, Korean,
# Norwegian, Polish, Portuguese, Russian, Spanish, Swedish
LOCALES = (0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x11, 0x12, 0x13, 0x15)

XML = """<?xml version="1.0" encoding="utf-8"?>
<I c="PieMenuCategory" i="pie_menu_category" m="interactions.pie_menu_category" n="{name}" s="{id}">
  <T n="_collapsible">False</T>
  <T n="_display_name">0x{key:08X}<!--{text}--></T>
  <T n="_display_priority">1</T>
</I>
"""

# SimData column types: number, alignment and layout of a value
BOOL, INT32, INT64, VECTOR, REFERENCE, RESOURCE, STRING_KEY = 0, 6, 8, 14, 18, 19, 20
LAYOUT = {BOOL: (1, "<?"), INT32: (4, "<i"), INT64: (8, "<q"), VECTOR: (4, "<iI"), REFERENCE: (8, "<Q"),
          RESOURCE: (8, "<QII"), STRING_KEY: (4, "<I")}
NOTHING = -0x80000000           # "points nowhere"
SCHEMA, SCHEMA_HASH = "PieMenuCategory", 0xE2EAA141


def fnv(text, bits):
    """FNV-1 of the name in small letters, as the game's files and other mods use it."""
    value, prime = {32: (0x811C9DC5, 0x01000193), 64: (0xCBF29CE484222325, 0x100000001B3)}[bits]
    for byte in text.lower().encode("utf-8"):
        value = (value * prime) % (1 << bits) ^ byte
    return value


def group_id(language):
    return fnv(GROUPS[language][0], 64) | 1 << 63      # the high bit: a mod's id, not the game's


def string_key(language):
    return fnv(GROUPS[language][0], 32)


def tuning(language):
    name, text = GROUPS[language]
    return XML.format(name=name, id=group_id(language), key=string_key(language), text=text).encode("utf-8")


def simdata(language):
    """One row with the same values as the XML, then the description of its columns, then their names."""
    columns = (("_collapsible", BOOL, (False,)),
               ("_display_name", STRING_KEY, (string_key(language),)),
               ("_display_priority", INT32, (1,)),
               ("_icon", RESOURCE, (0, 0, 0)),
               ("_parent", REFERENCE, (0,)),
               ("_special_category", INT64, (0,)),
               ("always_show_disabled_interactions", BOOL, (False,)),
               ("mood_overrides", VECTOR, (NOTHING, 0)))
    row, places = b"", {}
    for name, kind, value in columns:
        align, layout = LAYOUT[kind]
        row += bytes(-len(row) % align)
        places[name] = len(row)
        row += struct.pack(layout, *value)
    row += bytes(-len(row) % 8)

    names, name_at = b"", {}
    for name in [c[0] for c in columns] + [SCHEMA, GROUPS[language][0]]:
        name_at[name] = len(names)
        names += name.encode("ascii") + b"\0"

    row_at = 64                                         # after the header (32) and the table's entry (28)
    schema_at = row_at + len(row) + -len(row) % 16
    names_at = schema_at + 24 + 20 * len(columns)

    def name_ref(name, here):                           # places are counted from the field itself
        return names_at + name_at[name] - here, fnv(name, 32)

    out = struct.pack("<4sIiiiiI4x", b"DATA", 0x101, 32 - 8, 1, schema_at - 16, 1, 0)
    out += struct.pack("<iIiIIiI", *(name_ref(GROUPS[language][0], 32) + (
        schema_at - 40, 13, len(row), row_at - 52, 1)))                         # 13: a row of columns
    out += bytes(row_at - len(out)) + row
    out += bytes(schema_at - len(out))
    out += struct.pack("<iIIIiI", *(name_ref(SCHEMA, schema_at) + (
        SCHEMA_HASH, len(row), 24 - 16, len(columns))))
    for name, kind, _ in sorted(columns, key=lambda c: fnv(c[0], 32)):          # the game looks them up by hash
        out += struct.pack("<iIHHIi", *(name_ref(name, len(out)) + (kind, 0, places[name], NOTHING)))
    return out + names


def string_table():
    texts = [(string_key(lang), GROUPS[lang][1].encode("utf-8")) for lang in sorted(GROUPS)]
    out = struct.pack("<4sHBQ2xI", b"STBL", 5, 0, len(texts), sum(len(t) + 1 for _, t in texts))
    for key, text in texts:
        out += struct.pack("<IBH", key, 0, len(text)) + text
    return out


def resources():
    """[(type, group, instance, bytes)]"""
    out = []
    for lang in sorted(GROUPS):
        out.append((TUNING, 0, group_id(lang), tuning(lang)))
        out.append((SIMDATA, SIMDATA_GROUP, group_id(lang), simdata(lang)))
    base = fnv("Simulka_Menu_Strings", 64) & (1 << 56) - 1
    for locale in LOCALES:
        out.append((STRINGS, 0x80000000 if locale else 0, locale << 56 | base, string_table()))
    return out


def package():
    """The whole file. The same bytes every time: no dates, and a fixed order."""
    body, index = b"", struct.pack("<I", 0)
    for kind, group, instance, data in resources():
        packed = zlib.compress(data, 9)
        index += struct.pack("<IIIIIIIHH", kind, group, instance >> 32, instance & 0xFFFFFFFF, 96 + len(body),
                             len(packed) | 0x80000000, len(data), 0x5A42, 1)
        body += packed
    # the index size at byte 44 must be right, or the game doesn't start (see ui/README.md)
    head = struct.pack("<4sII24xI4xI12xIQ24x", b"DBPF", 2, 1, len(index) // 32, len(index), 3, 96 + len(body))
    return head + body + index


if __name__ == "__main__":
    with open(sys.argv[1], "wb") as fh:
        fh.write(package())
