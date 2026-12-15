"""Allow POS sale deductions in the append-only stock movement ledger."""

VERSION = 6
NAME = "sale_stock_movements"


def up(connection):
    # Preserve reversal rows that reference other movements while replacing the
    # CHECK constraint. Deferred checks are validated when the migration commits.
    connection.execute("PRAGMA defer_foreign_keys = ON")
    connection.execute(
        "CREATE TABLE stock_movements_new ("
        "movement_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "ingredient_id INTEGER NOT NULL REFERENCES ingredients(ingredient_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "ingredient_name_snapshot TEXT NOT NULL, "
        "movement_type TEXT NOT NULL CHECK(movement_type IN ('Opening','Purchase','Wastage','Adjustment','Reversal','Sale')), "
        "direction TEXT NOT NULL CHECK(direction IN ('IN','OUT')), "
        "quantity_micro INTEGER NOT NULL CHECK(typeof(quantity_micro)='integer' AND quantity_micro > 0), "
        "occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), "
        "reference_type TEXT NOT NULL DEFAULT '', reference_id INTEGER, reference TEXT NOT NULL DEFAULT '', "
        "reason TEXT NOT NULL DEFAULT '' CHECK(length(reason) <= 1000), "
        "source_purchase_id INTEGER REFERENCES stock_purchases(purchase_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "reversal_of_movement_id INTEGER UNIQUE REFERENCES stock_movements_new(movement_id) ON UPDATE RESTRICT ON DELETE RESTRICT"
        ")"
    )
    connection.execute(
        "INSERT INTO stock_movements_new(movement_id,ingredient_id,ingredient_name_snapshot,movement_type,direction,"
        "quantity_micro,occurred_at,reference_type,reference_id,reference,reason,source_purchase_id,reversal_of_movement_id) "
        "SELECT movement_id,ingredient_id,ingredient_name_snapshot,movement_type,direction,quantity_micro,occurred_at,"
        "reference_type,reference_id,reference,reason,source_purchase_id,reversal_of_movement_id FROM stock_movements"
    )
    connection.execute("DROP TABLE stock_movements")
    connection.execute("ALTER TABLE stock_movements_new RENAME TO stock_movements")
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
        "CREATE TRIGGER stock_movements_no_replace BEFORE INSERT ON stock_movements "
        "WHEN EXISTS(SELECT 1 FROM stock_movements WHERE movement_id=NEW.movement_id) "
        "OR (NEW.reversal_of_movement_id IS NOT NULL AND EXISTS(SELECT 1 FROM stock_movements "
        "WHERE reversal_of_movement_id=NEW.reversal_of_movement_id)) "
        "BEGIN SELECT RAISE(ABORT, 'stock movements are append-only'); END"
    )
