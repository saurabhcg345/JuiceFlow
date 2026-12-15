"""Parameterized persistence operations for application settings."""

from juiceflow.database.connection import connect, get_database_path, transaction
from juiceflow.settings_defaults import SHOP_SETTING_DEFAULTS


class SettingsRepository:
    KEYS = frozenset({"shop_name", "shop_phone", "shop_address", "currency_code", "timezone"})

    def __init__(self, database_path=None):
        self.database_path = database_path or get_database_path()

    def get_all(self):
        connection = connect(self.database_path)
        try:
            rows = connection.execute("SELECT key, value FROM app_settings ORDER BY key").fetchall()
            return {row["key"]: row["value"] for row in rows}
        finally:
            connection.close()

    def update_many(self, values: dict[str, str]) -> None:
        unknown = set(values) - self.KEYS
        if unknown:
            raise ValueError("Unsupported shop setting")
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                connection.executemany(
                    "INSERT INTO app_settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
                    "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')",
                    tuple(values.items()),
                )
        finally:
            connection.close()

    def reset_defaults(self) -> None:
        """Atomically restore every required setting without deleting any keys."""
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                connection.executemany(
                    "INSERT INTO app_settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
                    "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')",
                    tuple(SHOP_SETTING_DEFAULTS.items()),
                )
        finally:
            connection.close()
