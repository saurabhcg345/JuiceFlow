"""Track one-time starter-menu stock initialization per ingredient."""

VERSION = 11
NAME = "starter_menu_stock"


def up(connection):
    connection.execute(
        "CREATE TABLE starter_menu_stock_seeds ("
        "seed_key TEXT PRIMARY KEY CHECK(length(seed_key) BETWEEN 1 AND 120), "
        "ingredient_id INTEGER NOT NULL UNIQUE REFERENCES ingredients(ingredient_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "target_quantity_micro INTEGER NOT NULL CHECK(typeof(target_quantity_micro)='integer' AND target_quantity_micro > 0), "
        "seeded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
        ")"
    )
    connection.execute(
        "CREATE TRIGGER starter_menu_stock_seeds_no_update BEFORE UPDATE ON starter_menu_stock_seeds "
        "BEGIN SELECT RAISE(ABORT, 'starter stock seed records are immutable'); END"
    )
    connection.execute(
        "CREATE TRIGGER starter_menu_stock_seeds_no_delete BEFORE DELETE ON starter_menu_stock_seeds "
        "BEGIN SELECT RAISE(ABORT, 'starter stock seed records are retained'); END"
    )
