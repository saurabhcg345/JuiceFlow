from juiceflow.database.connection import connect
from juiceflow.database.inventory_repositories import IngredientRepository
from juiceflow.database.migrations import run_migrations
from juiceflow.services.ingredients import IngredientService


def test_sale_movement_migration_preserves_existing_ledger(tmp_path, monkeypatch):
    import juiceflow.database.migrations as migrations

    database_path = tmp_path / "ledger-upgrade.sqlite3"
    all_migrations = migrations._migration_modules
    monkeypatch.setattr(migrations, "_migration_modules", lambda: [m for m in all_migrations() if m.VERSION <= 5])
    assert run_migrations(database_path) == 5
    ingredients = IngredientRepository(database_path)
    ingredient_id = IngredientService(ingredients).create_ingredient("Orange", base_unit="kg", opening_stock="1")
    connection = connect(database_path)
    try:
        # Add a reversal so the migration also exercises the ledger self-reference.
        opening_id = connection.execute(
            "SELECT movement_id FROM stock_movements WHERE ingredient_id=?", (ingredient_id,)
        ).fetchone()[0]
    finally:
        connection.close()
    ingredients.reverse_movement(opening_id, "Historical correction")
    connection = connect(database_path)
    try:
        before = [tuple(row) for row in connection.execute("SELECT * FROM stock_movements ORDER BY movement_id")]
    finally:
        connection.close()

    monkeypatch.setattr(migrations, "_migration_modules", all_migrations)
    assert run_migrations(database_path) == 10
    connection = connect(database_path)
    try:
        after = [tuple(row) for row in connection.execute("SELECT * FROM stock_movements ORDER BY movement_id")]
        assert after == before
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        connection.execute(
            "INSERT INTO stock_movements(ingredient_id,ingredient_name_snapshot,movement_type,direction,quantity_micro) "
            "VALUES (?,?,?,?,?)", (ingredient_id, "Orange", "Sale", "OUT", 1)
        )
        assert connection.execute("SELECT COUNT(*) FROM stock_movements WHERE movement_type='Sale'").fetchone()[0] == 1
    finally:
        connection.close()
