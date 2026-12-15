"""Create ingredients, recipes, purchases, and an append-only stock ledger."""

VERSION = 3
NAME = "recipes_and_inventory"


def up(connection):
    connection.execute(
        "CREATE TABLE ingredients ("
        "ingredient_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "ingredient_name TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK(length(trim(ingredient_name)) BETWEEN 1 AND 120), "
        "description TEXT NOT NULL DEFAULT '' CHECK(length(description) <= 1000), "
        "base_unit TEXT NOT NULL CHECK(base_unit IN ('kg','gram','litre','ml','piece')), "
        "opening_micro INTEGER NOT NULL DEFAULT 0 CHECK(typeof(opening_micro)='integer' AND opening_micro >= 0), "
        "minimum_micro INTEGER NOT NULL DEFAULT 0 CHECK(typeof(minimum_micro)='integer' AND minimum_micro >= 0), "
        "status TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Inactive')), "
        "created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), "
        "updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
        ")"
    )
    connection.execute(
        "CREATE TABLE recipes ("
        "recipe_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "product_id INTEGER NOT NULL UNIQUE REFERENCES products(product_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "instructions TEXT NOT NULL DEFAULT '' CHECK(length(instructions) <= 2000), "
        "created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), "
        "updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
        ")"
    )
    connection.execute(
        "CREATE TABLE recipe_ingredients ("
        "recipe_ingredient_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "recipe_id INTEGER NOT NULL REFERENCES recipes(recipe_id) ON UPDATE RESTRICT ON DELETE CASCADE, "
        "ingredient_id INTEGER NOT NULL REFERENCES ingredients(ingredient_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "quantity_micro INTEGER NOT NULL CHECK(typeof(quantity_micro)='integer' AND quantity_micro > 0), "
        "unit TEXT NOT NULL CHECK(unit IN ('kg','gram','litre','ml','piece')), "
        "UNIQUE(recipe_id, ingredient_id)"
        ")"
    )
    connection.execute(
        "CREATE TABLE stock_purchases ("
        "purchase_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "purchase_date TEXT NOT NULL CHECK(length(purchase_date)=10), "
        "supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "supplier_name_snapshot TEXT NOT NULL, "
        "reference_number TEXT NOT NULL DEFAULT '' CHECK(length(reference_number) <= 120), "
        "notes TEXT NOT NULL DEFAULT '' CHECK(length(notes) <= 2000), "
        "total_paise INTEGER NOT NULL CHECK(typeof(total_paise)='integer' AND total_paise >= 0), "
        "created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
        ")"
    )
    connection.execute(
        "CREATE TABLE stock_purchase_lines ("
        "purchase_line_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "purchase_id INTEGER NOT NULL REFERENCES stock_purchases(purchase_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "ingredient_id INTEGER NOT NULL REFERENCES ingredients(ingredient_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "ingredient_name_snapshot TEXT NOT NULL, "
        "quantity_micro INTEGER NOT NULL CHECK(typeof(quantity_micro)='integer' AND quantity_micro > 0), "
        "unit TEXT NOT NULL CHECK(unit IN ('kg','gram','litre','ml','piece')), "
        "unit_cost_paise INTEGER NOT NULL CHECK(typeof(unit_cost_paise)='integer' AND unit_cost_paise >= 0), "
        "line_total_paise INTEGER NOT NULL CHECK(typeof(line_total_paise)='integer' AND line_total_paise >= 0), "
        "UNIQUE(purchase_id, ingredient_id)"
        ")"
    )
    connection.execute(
        "CREATE TABLE stock_movements ("
        "movement_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "ingredient_id INTEGER NOT NULL REFERENCES ingredients(ingredient_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "ingredient_name_snapshot TEXT NOT NULL, "
        "movement_type TEXT NOT NULL CHECK(movement_type IN ('Opening','Purchase','Wastage','Adjustment','Reversal')), "
        "direction TEXT NOT NULL CHECK(direction IN ('IN','OUT')), "
        "quantity_micro INTEGER NOT NULL CHECK(typeof(quantity_micro)='integer' AND quantity_micro > 0), "
        "occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), "
        "reference_type TEXT NOT NULL DEFAULT '', "
        "reference_id INTEGER, "
        "reference TEXT NOT NULL DEFAULT '', "
        "reason TEXT NOT NULL DEFAULT '' CHECK(length(reason) <= 1000), "
        "source_purchase_id INTEGER REFERENCES stock_purchases(purchase_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "reversal_of_movement_id INTEGER UNIQUE REFERENCES stock_movements(movement_id) ON UPDATE RESTRICT ON DELETE RESTRICT"
        ")"
    )
    connection.execute("CREATE INDEX idx_ingredients_status_name ON ingredients(status, ingredient_name COLLATE NOCASE)")
    connection.execute("CREATE INDEX idx_recipe_ingredients_ingredient ON recipe_ingredients(ingredient_id)")
    connection.execute("CREATE INDEX idx_purchase_date ON stock_purchases(purchase_date DESC)")
    connection.execute("CREATE INDEX idx_stock_movements_ingredient_time ON stock_movements(ingredient_id, occurred_at DESC)")
    connection.execute("CREATE INDEX idx_stock_movements_type_time ON stock_movements(movement_type, occurred_at DESC)")
    connection.execute(
        "CREATE TRIGGER stock_movements_no_update BEFORE UPDATE ON stock_movements "
        "BEGIN SELECT RAISE(ABORT, 'stock movements are append-only'); END"
    )
    connection.execute(
        "CREATE TRIGGER stock_movements_no_delete BEFORE DELETE ON stock_movements "
        "BEGIN SELECT RAISE(ABORT, 'stock movements are append-only'); END"
    )
    connection.execute(
        "CREATE TRIGGER stock_purchases_no_update BEFORE UPDATE ON stock_purchases "
        "BEGIN SELECT RAISE(ABORT, 'stock purchases are historical records'); END"
    )
    connection.execute(
        "CREATE TRIGGER stock_purchases_no_delete BEFORE DELETE ON stock_purchases "
        "BEGIN SELECT RAISE(ABORT, 'stock purchases are historical records'); END"
    )
    connection.execute(
        "CREATE TRIGGER stock_purchase_lines_no_update BEFORE UPDATE ON stock_purchase_lines "
        "BEGIN SELECT RAISE(ABORT, 'stock purchase lines are historical records'); END"
    )
    connection.execute(
        "CREATE TRIGGER stock_purchase_lines_no_delete BEFORE DELETE ON stock_purchase_lines "
        "BEGIN SELECT RAISE(ABORT, 'stock purchase lines are historical records'); END"
    )
