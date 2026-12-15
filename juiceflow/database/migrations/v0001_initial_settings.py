"""Create the initial shop configuration store."""

from juiceflow.settings_defaults import SHOP_SETTING_DEFAULTS

VERSION = 1
NAME = "initial_settings"

def up(connection):
    connection.execute(
        "CREATE TABLE app_settings ("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL, "
        "updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))"
    )
    connection.executemany(
        "INSERT INTO app_settings(key, value) VALUES (?, ?)", SHOP_SETTING_DEFAULTS.items()
    )
