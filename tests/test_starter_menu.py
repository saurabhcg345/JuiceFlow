from juiceflow.database.catalog_repositories import CategoryRepository, ProductRepository
from juiceflow.database.connection import connect
from juiceflow.database.inventory_repositories import IngredientRepository, RecipeRepository
from juiceflow.database.order_repository import OrderRepository
from juiceflow.services.orders import OrderService
from juiceflow.services.starter_menu import STARTER_PRODUCTS, seed_starter_menu
from juiceflow.ui.pages.pos import _product_image_path


def _counts(path):
    connection = connect(path)
    try:
        return {
            "products": connection.execute("SELECT COUNT(*) FROM products").fetchone()[0],
            "ingredients": connection.execute("SELECT COUNT(*) FROM ingredients").fetchone()[0],
            "recipes": connection.execute("SELECT COUNT(*) FROM recipes").fetchone()[0],
            "movements": connection.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0],
        }
    finally:
        connection.close()


def test_starter_menu_is_complete_orderable_and_idempotent(database_path):
    first = seed_starter_menu(database_path)
    assert len(first["products_added"]) == 20
    assert len(first["recipes_added"]) == 20
    assert _counts(database_path) == {"products": 20, "ingredients": 19, "recipes": 20, "movements": 19}
    images = [_product_image_path(item.name) for item in STARTER_PRODUCTS]
    assert all(images)
    assert len(set(images)) == 20
    assert _product_image_path("Unlisted Juice") is None

    service = OrderService(OrderRepository(database_path))
    products, _ = service.catalog()
    assert len(products) == 20
    assert all(product["orderable"] for product in products)
    cart = {product["product_id"]: 1 for product in products}
    order = service.place_order(cart, "At pickup", "Asia/Kolkata", "starter-menu-order")
    assert len(order["items"]) == 20

    connection = connect(database_path)
    try:
        movements = connection.execute(
            "SELECT ingredient_id,quantity_micro,movement_type,reference_type,reference_id FROM stock_movements "
            "WHERE reference_type='order' AND reference_id=? AND direction='OUT'",
            (order["order_id"],),
        ).fetchall()
        assert len(movements) == 19  # shared recipe ingredients are aggregated by POS
        assert all(row["movement_type"] == "Sale" for row in movements)
        assert all(row["quantity_micro"] > 0 for row in movements)
        expected = dict(connection.execute(
            "SELECT ingredient_id,SUM(consumed_quantity_micro) FROM order_ingredient_consumption "
            "WHERE order_id=? GROUP BY ingredient_id",
            (order["order_id"],),
        ).fetchall())
        deducted = {row["ingredient_id"]: row["quantity_micro"] for row in movements}
        assert deducted == expected
        after_order = connection.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0]
    finally:
        connection.close()

    second = seed_starter_menu(database_path)
    assert not any(second.values())
    assert _counts(database_path)["movements"] == after_order
    assert len(STARTER_PRODUCTS) == 20


def test_seeding_preserves_existing_product_price_recipe_and_stock(database_path):
    categories = CategoryRepository(database_path)
    products = ProductRepository(database_path)
    ingredients = IngredientRepository(database_path)
    recipes = RecipeRepository(database_path)

    category_id = categories.create("Existing", "", "Active")
    product_id = products.create("Orange Juice", category_id, "User item", 12345, "Available")
    ingredient_id = ingredients.create("Orange", "User ingredient", "kg", 1_000_000_000, 0, "Active")
    recipes.create(product_id, "User recipe", [{
        "ingredient_id": ingredient_id,
        "quantity_micro": 125_000_000,
        "unit": "kg",
    }])

    seed_starter_menu(database_path)
    product = products.get(product_id)
    recipe = recipes.get(1)
    ingredient = ingredients.get(ingredient_id)
    assert product["selling_price_paise"] == 12345
    assert recipe["instructions"] == "User recipe"
    assert recipe["ingredients"][0]["quantity_micro"] == 125_000_000
    assert ingredient["stock_micro"] == 2_000_000_000
    assert _counts(database_path)["movements"] == 20
    connection = connect(database_path)
    try:
        topups = connection.execute(
            "SELECT movement_type,quantity_micro,reference_type FROM stock_movements "
            "WHERE ingredient_id=? AND reference_type='starter_menu'",
            (ingredient_id,),
        ).fetchall()
        assert [tuple(row) for row in topups] == [("Adjustment", 1_000_000_000, "starter_menu")]
        before_retry = connection.execute("SELECT COUNT(*) FROM stock_movements").fetchone()[0]
    finally:
        connection.close()

    seed_starter_menu(database_path)
    assert ingredients.get(ingredient_id)["stock_micro"] == 2_000_000_000
    assert _counts(database_path)["movements"] == before_retry
