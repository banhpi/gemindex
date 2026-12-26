"""GemMiner standalone content updater.

The updater is a separate app. It never imports the game server and only writes
files declared in ``updater.manifest`` after an explicit apply or restore.
"""

__version__ = "1.1.1"
UPDATER_SCHEMA = "gemminer.updater.v1"
