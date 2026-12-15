import pytest

from juiceflow.database.catalog_repositories import CategoryRepository, ProductRepository
from juiceflow.database.connection import connect
from juiceflow.database.inventory_repositories import IngredientRepository, RecipeRepository
from juiceflow.database.order_repository import OrderRepository
from juiceflow.services.categories import CategoryService
from juiceflow.services.ingredients import IngredientService
from juiceflow.services.inventory import InventoryService
from juiceflow.services.orders import OrderService
from juiceflow.services.products import ProductService
from juiceflow.services.recipes import RecipeService
from juiceflow.utils.errors import ValidationError


def setup_menu(path):
    categories = CategoryRepository(path)
    products = ProductRepository(path)
    ingredients_repo = IngredientRepository(path)
    category_id = CategoryService(categories).create_category("Juices")
    product_id = ProductService(products, categories).create_product("Orange Juice", category_id, "", 8500)
    ingredient_id = IngredientService(ingredients_repo).create_ingredient("Orange", base_unit="kg", opening_stock="1")
    recipes = RecipeService(RecipeRepository(path), ingredients_repo, products)
    recipes.create_recipe(product_id, "Fresh pressed", [{"ingredient_id": ingredient_id, "quantity": "0.25", "unit": "kg"}])
    return product_id, ingredient_id, recipes, products


def test_pos_order_snapshots_stock_tokens_and_payment(database_path):
    product_id, ingredient_id, recipes, products = setup_menu(database_path)
    service = OrderService(OrderRepository(database_path))
    catalog, _ = service.catalog()
    assert catalog[0]["orderable"]
    first = service.place_order({product_id: 2}, "Immediate", "Asia/Kolkata", "pos-first")
    assert first["daily_token"] == 1 and first["total_paise"] == 17000
    assert first["payment_status"] == "Paid"
    repeated = service.place_order({product_id: 2}, "Immediate", "Asia/Kolkata", "pos-first")
    assert repeated['duplicate'] is True and repeated['order_id'] == first['order_id']
    with pytest.raises(ValidationError, match='different order details'):
        service.place_order({product_id: 1}, "Immediate", "Asia/Kolkata", "pos-first")
    connection = connect(database_path)
    try:
        assert connection.execute('SELECT COUNT(*) FROM orders').fetchone()[0] == 1
        assert connection.execute('SELECT COUNT(*) FROM payments WHERE order_id=?', (first['order_id'],)).fetchone()[0] == 1
    finally:
        connection.close()
    recipes.update_recipe(recipes.list_recipes()[0]["recipe_id"], product_id, "Changed", [
        {"ingredient_id": ingredient_id, "quantity": "0.5", "unit": "kg"}
    ])
    second = service.place_order({product_id: 1}, "At pickup", "Asia/Kolkata", "pos-second")
    assert second["daily_token"] == 2 and second["payment_status"] == "Pending"
    connection = connect(database_path)
    try:
        sale = connection.execute("SELECT movement_type,reference_type,reference_id,quantity_micro FROM stock_movements WHERE reference_id=? AND direction='OUT'", (first["order_id"],)).fetchone()
        assert tuple(sale) == ('Sale', 'order', first['order_id'], 500_000_000)
        assert connection.execute("SELECT consumed_quantity_micro FROM order_ingredient_consumption WHERE order_id=?", (first["order_id"],)).fetchone()[0] == 500_000_000
        assert connection.execute("SELECT COUNT(*) FROM payments WHERE order_id=?", (first["order_id"],)).fetchone()[0] == 1
        assert tuple(connection.execute("SELECT method,idempotency_key FROM payments WHERE order_id=?", (first["order_id"],)).fetchone()) == ("Cash", f"immediate-order:{first['order_id']}")
        assert connection.execute("SELECT COUNT(*) FROM payments WHERE order_id=?", (second["order_id"],)).fetchone()[0] == 0
        before = connection.execute("SELECT SUM(quantity_micro) FROM stock_movements WHERE ingredient_id=?", (ingredient_id,)).fetchone()[0]
        movement_count = connection.execute("SELECT COUNT(*) FROM stock_movements WHERE ingredient_id=?", (ingredient_id,)).fetchone()[0]
        opening = connection.execute("SELECT movement_id,ingredient_name_snapshot,movement_type,direction,quantity_micro FROM stock_movements WHERE ingredient_id=? AND movement_type='Opening'", (ingredient_id,)).fetchone()
        assert tuple(opening[1:]) == ('Orange', 'Opening', 'IN', 1_000_000_000)
    finally:
        connection.close()
    with pytest.raises(ValidationError, match="Insufficient stock"):
        service.place_order({product_id: 10}, "Immediate", "Asia/Kolkata", "pos-insufficient")
    connection = connect(database_path)
    try:
        after = connection.execute("SELECT SUM(quantity_micro) FROM stock_movements WHERE ingredient_id=?", (ingredient_id,)).fetchone()[0]
        assert connection.execute("SELECT COUNT(*) FROM stock_movements WHERE ingredient_id=?", (ingredient_id,)).fetchone()[0] == movement_count
        assert after == before
        assert connection.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 2
    finally:
        connection.close()
    InventoryService(ingredient_repository=IngredientRepository(database_path)).adjust_stock(
        ingredient_id, "0.1", "IN", "Manual stock correction"
    )
    connection = connect(database_path)
    try:
        assert connection.execute("SELECT movement_type FROM stock_movements WHERE ingredient_id=? ORDER BY movement_id DESC LIMIT 1", (ingredient_id,)).fetchone()[0] == 'Adjustment'
        assert connection.execute("SELECT movement_id,ingredient_name_snapshot,movement_type,direction,quantity_micro FROM stock_movements WHERE ingredient_id=? AND movement_type='Opening'", (ingredient_id,)).fetchone() == opening
    finally:
        connection.close()
