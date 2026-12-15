"""Idempotent starter menu for a small JuiceFlow shop.

Run with ``python -m juiceflow.services.starter_menu``. Existing catalog,
recipe, and stock records are treated as user data and are never replaced.
"""

from dataclasses import dataclass
import logging
import re

from juiceflow.database.catalog_repositories import CategoryRepository, ProductRepository
from juiceflow.database.connection import get_database_path
from juiceflow.database.inventory_repositories import IngredientRepository, RecipeRepository
from juiceflow.database.migrations import run_migrations
from juiceflow.services.categories import CategoryService
from juiceflow.services.ingredients import IngredientService
from juiceflow.services.products import ProductService
from juiceflow.services.recipes import RecipeService
from juiceflow.utils.quantities import quantity_to_micro

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StarterProduct:
    name: str
    price_paise: int
    category: str
    recipe: tuple[tuple[str, str], ...]


STARTER_PRODUCTS = (
    StarterProduct("Orange Juice", 8000, "Citrus & Melon", (("Orange", "0.25"),)),
    StarterProduct("Sweet Lime Juice", 8000, "Citrus & Melon", (("Sweet Lime", "0.30"),)),
    StarterProduct("Mosambi Juice", 9000, "Citrus & Melon", (("Mosambi", "0.30"),)),
    StarterProduct("Watermelon Juice", 7000, "Citrus & Melon", (("Watermelon", "0.35"),)),
    StarterProduct("Mango Juice", 10000, "Tropical & Blends", (("Mango", "0.30"),)),
    StarterProduct("Pineapple Juice", 9000, "Tropical & Blends", (("Pineapple", "0.30"),)),
    StarterProduct("Pomegranate Juice", 14000, "Tropical & Blends", (("Pomegranate", "0.30"),)),
    StarterProduct("Apple Juice", 10000, "Fruit Favorites", (("Apple", "0.30"),)),
    StarterProduct("Grape Juice", 10000, "Fruit Favorites", (("Grape", "0.30"),)),
    StarterProduct("Strawberry Juice", 14000, "Fruit Favorites", (("Strawberry", "0.25"),)),
    StarterProduct("Kiwi Juice", 15000, "Fruit Favorites", (("Kiwi", "0.25"),)),
    StarterProduct("Guava Juice", 8000, "Tropical & Blends", (("Guava", "0.30"),)),
    StarterProduct("Papaya Juice", 8000, "Tropical & Blends", (("Papaya", "0.35"),)),
    StarterProduct("Muskmelon Juice", 8000, "Citrus & Melon", (("Muskmelon", "0.35"),)),
    StarterProduct("Carrot Juice", 8000, "Roots & Wellness", (("Carrot", "0.25"),)),
    StarterProduct("Beetroot Juice", 8000, "Roots & Wellness", (("Beetroot", "0.20"),)),
    StarterProduct("ABC Juice (Apple, Beetroot, Carrot)", 10000, "Roots & Wellness", (
        ("Apple", "0.10"), ("Beetroot", "0.10"), ("Carrot", "0.10"),
    )),
    StarterProduct("Lemon Mint Juice", 6000, "Citrus & Melon", (("Lemon", "0.04"), ("Mint", "0.005"))),
    StarterProduct("Pineapple Mint Juice", 10000, "Tropical & Blends", (("Pineapple", "0.30"), ("Mint", "0.005"))),
    StarterProduct("Mixed Fruit Juice", 12000, "Tropical & Blends", (
        ("Apple", "0.10"), ("Banana", "0.10"), ("Pineapple", "0.10"), ("Papaya", "0.10"),
    )),
)

# Opening balances and minimums are deliberately comfortable for a demo menu.
FRUIT_INGREDIENTS = (
    "Orange", "Sweet Lime", "Mosambi", "Watermelon", "Mango", "Pineapple",
    "Pomegranate", "Apple", "Grape", "Strawberry", "Kiwi", "Guava", "Papaya",
    "Muskmelon", "Carrot", "Beetroot", "Lemon", "Banana",
)


def _find_by_name(rows, key, name):
    wanted = name.strip().casefold()
    return next((row for row in rows if row[key].strip().casefold() == wanted), None)


def seed_starter_menu(database_path=None):
    """Add missing starter records without changing existing prices, recipes, or stock."""
    path = database_path or get_database_path()
    run_migrations(path)

    category_repository = CategoryRepository(path)
    product_repository = ProductRepository(path)
    ingredient_repository = IngredientRepository(path)
    recipe_repository = RecipeRepository(path)
    category_service = CategoryService(category_repository)
    product_service = ProductService(product_repository, category_repository)
    ingredient_service = IngredientService(ingredient_repository)
    recipe_service = RecipeService(recipe_repository, ingredient_repository, product_repository)

    report = {
        "products_added": [], "recipes_added": [], "ingredients_added": [],
        "categories_added": [], "stock_topups": [],
    }
    categories = category_service.list_categories()
    category_ids = {}
    for name in dict.fromkeys(item.category for item in STARTER_PRODUCTS):
        existing = _find_by_name(categories, "category_name", name)
        if existing and existing["status"] == "Active":
            category_ids[name] = existing["category_id"]
        elif existing:
            # Keep an inactive user category untouched; create an active starter category.
            active_name = f"Starter {name}"
            fallback = _find_by_name(categories, "category_name", active_name)
            if fallback and fallback["status"] == "Active":
                category_ids[name] = fallback["category_id"]
            elif not fallback:
                category_id = category_service.create_category(active_name, "Active category for the starter juice menu")
                category_ids[name] = category_id
                categories.append(category_service.repository.get(category_id))
                report["categories_added"].append(active_name)
        else:
            category_id = category_service.create_category(name, "Starter juice menu")
            category_ids[name] = category_id
            categories.append(category_service.repository.get(category_id))
            report["categories_added"].append(name)

    ingredients = ingredient_service.list_ingredients()
    ingredient_ids = {}
    # Only missing ingredients receive opening stock. Existing stock is never reset or topped up.
    for name in FRUIT_INGREDIENTS + ("Mint",):
        existing = _find_by_name(ingredients, "ingredient_name", name)
        if existing is None:
            opening = "0.1" if name == "Mint" else "2"
            minimum = "0.025" if name == "Mint" else "0.25"
            ingredient_id = ingredient_service.create_ingredient(
                name,
                "Starter menu ingredient",
                base_unit="kg",
                opening_stock=opening,
                minimum_stock=minimum,
                status="Active",
            )
            existing = ingredient_service.get_ingredient(ingredient_id)
            ingredients.append(existing)
            report["ingredients_added"].append(name)
        if existing["status"] == "Active" and existing["base_unit"] in ("kg", "gram"):
            key = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
            target_micro = quantity_to_micro("0.1" if name == "Mint" else "2", "kg")
            topped_up = ingredient_repository.ensure_starter_stock_once(
                existing["ingredient_id"], key, target_micro,
            )
            if topped_up:
                report["stock_topups"].append(name)
            ingredient_ids[name] = existing["ingredient_id"]

    products = product_service.list_products()
    recipes = recipe_service.list_recipes()
    recipe_product_ids = {row["product_id"] for row in recipes}
    for item in STARTER_PRODUCTS:
        product = _find_by_name(products, "product_name", item.name)
        if product is None:
            category_id = category_ids.get(item.category)
            if category_id is None:
                logger.warning("Could not seed %s because no active category was available", item.name)
                continue
            product_id = product_service.create_product(
                item.name,
                category_id,
                "Starter menu item; price is editable in Product Management.",
                item.price_paise,
                "Available",
            )
            product = product_service.get_product(product_id)
            products.append(product)
            report["products_added"].append(item.name)

        # A user recipe is never replaced. Fill only a genuinely missing recipe.
        if product["product_id"] in recipe_product_ids:
            continue
        missing = [name for name, _ in item.recipe if name not in ingredient_ids]
        if missing:
            logger.warning("Could not seed recipe for %s; unavailable ingredients: %s", item.name, ", ".join(missing))
            continue
        recipe_service.create_recipe(
            product["product_id"],
            "Starter recipe per serving; editable in Recipe Management.",
            [
                {"ingredient_id": ingredient_ids[name], "quantity": quantity, "unit": "kg"}
                for name, quantity in item.recipe
            ],
        )
        recipe_product_ids.add(product["product_id"])
        report["recipes_added"].append(item.name)

    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    print(seed_starter_menu())
