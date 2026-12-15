import sqlite3

import pytest

from juiceflow.database.catalog_repositories import CategoryRepository, ProductRepository, SupplierRepository
from juiceflow.database.connection import connect
from juiceflow.database.inventory_repositories import IngredientRepository, InventoryRepository, RecipeRepository
from juiceflow.services.categories import CategoryService
from juiceflow.services.ingredients import IngredientService
from juiceflow.services.inventory import InventoryService
from juiceflow.services.products import ProductService
from juiceflow.services.recipes import RecipeService
from juiceflow.services.suppliers import SupplierService
from juiceflow.utils.errors import ConflictError, ValidationError
from juiceflow.utils.quantities import quantity_to_micro


def make_services(database_path):
    ingredient_repository = IngredientRepository(database_path)
    inventory_repository = InventoryRepository(database_path)
    recipe_repository = RecipeRepository(database_path)
    supplier_repository = SupplierRepository(database_path)
    category_repository = CategoryRepository(database_path)
    product_repository = ProductRepository(database_path)
    category_id = CategoryService(category_repository).create_category("Juices")
    product_id = ProductService(product_repository, category_repository).create_product("Orange Juice", category_id, "", 5000)
    supplier_id = SupplierService(supplier_repository).create_supplier("Citrus Farm")
    return (
        IngredientService(ingredient_repository),
        RecipeService(recipe_repository, ingredient_repository, product_repository),
        InventoryService(inventory_repository, ingredient_repository, supplier_repository),
        product_id,
        supplier_id,
        ingredient_repository,
    )


def test_ingredient_crud_opening_stock_and_validation(database_path):
    ingredients, _, _, _, _, repository = make_services(database_path)
    ingredient_id = ingredients.create_ingredient("Orange", "Fresh fruit", "kg", "2.5", "0.5")
    row = ingredients.get_ingredient(ingredient_id)
    assert row["opening_micro"] == 2_500_000_000
    assert row["stock_micro"] == 2_500_000_000
    assert row["minimum_micro"] == 500_000_000
    assert ingredients.list_ingredients(search="fresh", status="Active", unit="kg")
    ingredients.update_ingredient(ingredient_id, "Oranges", "Fruit", "kg", "0.75", "Inactive")
    assert ingredients.get_ingredient(ingredient_id)["status"] == "Inactive"
    assert ingredients.delete_ingredient(ingredient_id) is False
    assert ingredients.get_ingredient(ingredient_id)["status"] == "Inactive"
    with pytest.raises(ValidationError):
        ingredients.create_ingredient("Bad quantity", base_unit="ml", opening_stock="-1")
    with pytest.raises(ValidationError):
        ingredients.create_ingredient("Bad unit", base_unit="gallon")
    with pytest.raises(ConflictError, match="base unit cannot change"):
        ingredients.update_ingredient(ingredient_id, "Oranges", "Fruit", "gram", "10", "Inactive")


def test_recipe_create_edit_units_duplicates_and_inactive_readability(database_path):
    ingredients, recipes, _, product_id, _, ingredient_repository = make_services(database_path)
    orange = ingredients.create_ingredient("Orange", base_unit="kg")
    sugar = ingredients.create_ingredient("Sugar", base_unit="gram")
    water = ingredients.create_ingredient("Water", base_unit="litre")
    cup = ingredients.create_ingredient("Cup", base_unit="piece")
    recipe_id = recipes.create_recipe(product_id, "Blend until smooth", [
        {"ingredient_id": orange, "quantity": "0.25", "unit": "kg"},
        {"ingredient_id": sugar, "quantity": "20", "unit": "gram"},
        {"ingredient_id": water, "quantity": "0.15", "unit": "litre"},
        {"ingredient_id": cup, "quantity": "1", "unit": "piece"},
    ])
    recipe = recipes.get_recipe(recipe_id)
    assert len(recipe["ingredients"]) == 4
    orange_line = next(line for line in recipe["ingredients"] if line["ingredient_id"] == orange)
    assert orange_line["quantity_micro"] == quantity_to_micro("0.25", "kg")
    with pytest.raises(ValidationError, match="duplicate"):
        recipes.create_recipe(product_id + 100, "", [
            {"ingredient_id": orange, "quantity": "1", "unit": "kg"},
            {"ingredient_id": orange, "quantity": "2", "unit": "kg"},
        ])
    with pytest.raises(ValidationError, match="not compatible"):
        recipes.create_recipe(product_id + 101, "", [{"ingredient_id": orange, "quantity": "1", "unit": "litre"}])
    recipes.update_recipe(recipe_id, product_id, "Shake", [
        {"ingredient_id": orange, "quantity": "250", "unit": "gram"},
        {"ingredient_id": water, "quantity": "150", "unit": "ml"},
    ])
    assert len(recipes.get_recipe(recipe_id)["ingredients"]) == 2
    ingredients.update_ingredient(sugar, "Sugar", base_unit="gram", status="Inactive")
    # A prior recipe remains readable; saving it with an inactive ingredient is rejected.
    ingredients.update_ingredient(orange, "Orange", base_unit="kg", status="Inactive")
    assert recipes.get_recipe(recipe_id)["ingredients"]
    with pytest.raises(ValidationError, match="Inactive ingredients"):
        recipes.create_recipe(product_id + 100, "", [{"ingredient_id": orange, "quantity": "1", "unit": "kg"}])
    with pytest.raises(ValidationError, match="Inactive ingredients"):
        recipes.update_recipe(recipe_id, product_id, "New", [{"ingredient_id": orange, "quantity": "1", "unit": "kg"}])
    assert ingredient_repository.get(orange)["status"] == "Inactive"


def test_purchase_records_lines_and_updates_stock_atomically(database_path):
    ingredients, _, inventory, _, supplier_id, _ = make_services(database_path)
    orange = ingredients.create_ingredient("Orange", base_unit="kg")
    sugar = ingredients.create_ingredient("Sugar", base_unit="gram")
    purchase_id = inventory.record_purchase("2026-05-20", supplier_id, "INV-42", "Morning delivery", [
        {"ingredient_id": orange, "quantity": "0.25", "unit": "kg", "unit_cost": "100.00"},
        {"ingredient_id": sugar, "quantity": "100", "unit": "gram", "unit_cost": "0.50"},
    ])
    purchase = inventory.get_purchase(purchase_id)
    assert purchase["total_paise"] == 7500
    assert len(purchase["lines"]) == 2
    assert ingredients.get_ingredient(orange)["stock_micro"] == quantity_to_micro("0.25", "kg")
    assert ingredients.get_ingredient(sugar)["stock_micro"] == quantity_to_micro("100", "gram")
    assert len([row for row in inventory.list_movements() if row["reference_id"] == purchase_id]) == 2
    connection = connect(database_path)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="historical records"):
            connection.execute("UPDATE stock_purchases SET notes='changed' WHERE purchase_id=?", (purchase_id,))
        with pytest.raises(sqlite3.IntegrityError, match="historical records"):
            connection.execute("DELETE FROM stock_purchase_lines WHERE purchase_id=?", (purchase_id,))
    finally:
        connection.close()


def test_insert_or_replace_cannot_overwrite_inventory_history(database_path):
    ingredients, _, inventory, _, supplier_id, _ = make_services(database_path)
    orange = ingredients.create_ingredient("Orange", base_unit="kg", opening_stock="1")
    opening = next(row for row in inventory.list_movements() if row["movement_type"] == "Opening")
    purchase_id = inventory.record_purchase("2026-05-20", supplier_id, lines=[
        {"ingredient_id": orange, "quantity": "1", "unit": "kg", "unit_cost": "2.00"}
    ])
    purchase = inventory.get_purchase(purchase_id)
    line = purchase["lines"][0]
    connection = connect(database_path)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(
                "INSERT OR REPLACE INTO stock_movements(movement_id,ingredient_id,ingredient_name_snapshot,movement_type,direction,quantity_micro) "
                "VALUES (?,?,?,?,?,?)",
                (opening["movement_id"], orange, "Orange", "Adjustment", "IN", 123),
            )
        with pytest.raises(sqlite3.IntegrityError, match="historical records"):
            connection.execute(
                "INSERT OR REPLACE INTO stock_purchase_lines(purchase_line_id,purchase_id,ingredient_id,ingredient_name_snapshot,quantity_micro,unit,unit_cost_paise,line_total_paise) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (line["purchase_line_id"], purchase_id, orange, "Changed", 1, "kg", 0, 0),
            )
        with pytest.raises(sqlite3.IntegrityError, match="historical records"):
            connection.execute(
                "INSERT OR REPLACE INTO stock_purchases(purchase_id,purchase_date,supplier_id,supplier_name_snapshot,total_paise) "
                "VALUES (?,?,?,?,?)", (purchase_id, "2026-05-20", supplier_id, "Changed", 1)
            )
        saved_movement = connection.execute(
            "SELECT movement_type,quantity_micro FROM stock_movements WHERE movement_id=?", (opening["movement_id"],)
        ).fetchone()
        assert (saved_movement["movement_type"], saved_movement["quantity_micro"]) == ("Opening", 1_000_000_000)
        saved_line = connection.execute(
            "SELECT ingredient_name_snapshot,quantity_micro FROM stock_purchase_lines WHERE purchase_line_id=?",
            (line["purchase_line_id"],),
        ).fetchone()
        assert (saved_line["ingredient_name_snapshot"], saved_line["quantity_micro"]) == ("Orange", 1_000_000_000)
    finally:
        connection.close()


def test_failed_purchase_rolls_back_header_lines_and_movements(database_path):
    ingredients, _, inventory, _, supplier_id, _ = make_services(database_path)
    orange = ingredients.create_ingredient("Orange", base_unit="kg")
    connection = connect(database_path)
    try:
        connection.execute(
            "CREATE TRIGGER reject_purchase_movement BEFORE INSERT ON stock_movements "
            "WHEN NEW.movement_type='Purchase' BEGIN SELECT RAISE(ABORT, 'purchase failure'); END"
        )
    finally:
        connection.close()
    with pytest.raises(sqlite3.IntegrityError):
        inventory.record_purchase("2026-05-20", supplier_id, lines=[
            {"ingredient_id": orange, "quantity": "1", "unit": "kg", "unit_cost": "2.00"}
        ])
    assert inventory.list_purchases() == []
    assert ingredients.get_ingredient(orange)["stock_micro"] == 0
    assert inventory.list_movements() == []


def test_wastage_adjustment_reversal_and_append_only_ledger(database_path):
    ingredients, _, inventory, _, _, _ = make_services(database_path)
    orange = ingredients.create_ingredient("Orange", base_unit="kg", opening_stock="2")
    wastage_id = inventory.record_wastage(orange, "0.5", "Spoiled fruit")
    assert ingredients.get_ingredient(orange)["stock_micro"] == quantity_to_micro("1.5", "kg")
    with pytest.raises(ConflictError, match="Insufficient stock"):
        inventory.adjust_stock(orange, "2", "OUT", "Count correction")
    adjustment_id = inventory.adjust_stock(orange, "0.25", "IN", "Stock count correction")
    reversal_id = inventory.reverse_movement(adjustment_id, "Adjustment was entered in error")
    assert reversal_id > adjustment_id
    assert ingredients.get_ingredient(orange)["stock_micro"] == quantity_to_micro("1.5", "kg")
    with pytest.raises(ConflictError, match="already been reversed"):
        inventory.reverse_movement(adjustment_id, "Second attempt")
    opening_id = next(row["movement_id"] for row in inventory.list_movements() if row["movement_type"] == "Opening")
    with pytest.raises(ConflictError, match="stock has since been used"):
        inventory.reverse_movement(opening_id, "Would make stock negative")
    connection = connect(database_path)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM stock_movements WHERE movement_id=?", (wastage_id,))
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE stock_movements SET reason='changed' WHERE movement_id=?", (wastage_id,))
    finally:
        connection.close()


def test_dashboard_low_stock_out_of_stock_and_filters(database_path):
    ingredients, _, inventory, _, _, _ = make_services(database_path)
    low = ingredients.create_ingredient("Low", base_unit="ml", opening_stock="2", minimum_stock="3")
    empty = ingredients.create_ingredient("Empty", base_unit="piece")
    inactive = ingredients.create_ingredient("Inactive", base_unit="gram", status="Inactive")
    inventory.adjust_stock(low, "1", "IN", "Delivery")
    dashboard = inventory.get_dashboard(search="Low", movement_type="Adjustment")
    assert dashboard["active_ingredient_count"] == 2
    assert dashboard["stock_item_count"] == 1
    assert [row["ingredient_id"] for row in dashboard["low_stock"]] == [low]
    assert [row["ingredient_id"] for row in dashboard["out_of_stock"]] == [empty]
    assert dashboard["movements"] and dashboard["movements"][0]["ingredient_id"] == low
