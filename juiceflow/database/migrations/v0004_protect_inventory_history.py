"""Block INSERT OR REPLACE from overwriting inventory history rows."""

VERSION = 4
NAME = "protect_inventory_history"


def up(connection):
    connection.execute(
        "CREATE TRIGGER stock_movements_no_replace BEFORE INSERT ON stock_movements "
        "WHEN EXISTS(SELECT 1 FROM stock_movements WHERE movement_id=NEW.movement_id) "
        "OR (NEW.reversal_of_movement_id IS NOT NULL AND EXISTS("
        "SELECT 1 FROM stock_movements WHERE reversal_of_movement_id=NEW.reversal_of_movement_id)) "
        "BEGIN SELECT RAISE(ABORT, 'stock movements are append-only'); END"
    )
    connection.execute(
        "CREATE TRIGGER stock_purchase_lines_no_replace BEFORE INSERT ON stock_purchase_lines "
        "WHEN EXISTS(SELECT 1 FROM stock_purchase_lines WHERE purchase_line_id=NEW.purchase_line_id) "
        "OR EXISTS(SELECT 1 FROM stock_purchase_lines WHERE purchase_id=NEW.purchase_id AND ingredient_id=NEW.ingredient_id) "
        "BEGIN SELECT RAISE(ABORT, 'stock purchase lines are historical records'); END"
    )
    connection.execute(
        "CREATE TRIGGER stock_purchases_no_replace BEFORE INSERT ON stock_purchases "
        "WHEN EXISTS(SELECT 1 FROM stock_purchases WHERE purchase_id=NEW.purchase_id) "
        "BEGIN SELECT RAISE(ABORT, 'stock purchases are historical records'); END"
    )
