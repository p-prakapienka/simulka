# Simulka: AI conversations for The Sims 4, using your own free AI keys.
# The game imports this package when it loads Simulka.ts4script.
try:
    try:
        from simulka import migrate as _migrate
        _migrate.run()  # SimChatter -> Simulka: keep the player's keys and memories
    except Exception as _m:
        from simulka import core as _core
        _core.log_error("moving data from SimChatter failed: %r" % (_m,))
    from simulka import settings as _settings
    _settings.load()  # creates SimulkaData/Simulka_Settings.txt on first run (see core.data_dir)
    from simulka import commands  # noqa: F401  (console commands)
    from simulka import interactions  # noqa: F401  (click menu, added after a lot loads)
except Exception as _e:  # never break the game's script loading
    try:
        from simulka import core
        core.log_error("Simulka failed to load: %r" % (_e,))
    except Exception:
        pass
