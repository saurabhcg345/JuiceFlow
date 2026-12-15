"""Recipe use cases with unit compatibility and active-ingredient rules."""

import sqlite3

from juiceflow.database.inventory_repositories import IngredientRepository, RecipeRepository
from juiceflow.database.catalog_repositories import ProductRepository
from juiceflow.utils.errors import ConflictError, NotFoundError, ValidationError
from juiceflow.utils.quantities import quantity_to_micro, unit_dimension
from juiceflow.utils.validation import validate_optional_text


class RecipeService:
    def __init__(self, repository=None, ingredient_repository=None, product_repository=None):
        self.repository = repository or RecipeRepository()
        database_path = self.repository.database_path
        self.ingredient_repository = ingredient_repository or IngredientRepository(database_path)
        self.product_repository = product_repository or ProductRepository(database_path)

    def _validated(self, product_id, instructions, lines):
        if isinstance(product_id, bool) or not isinstance(product_id, int) or product_id <= 0:
            raise ValidationError("Select a valid product")
        instructions = validate_optional_text(instructions, "Instructions", max_length=2000)
        if not isinstance(lines, (list, tuple)) or not lines:
            raise ValidationError("A recipe must contain at least one ingredient")
        validated = []
        seen = set()
        for line in lines:
            ingredient_id = line.get("ingredient_id")
            if isinstance(ingredient_id, bool) or not isinstance(ingredient_id, int) or ingredient_id <= 0:
                raise ValidationError("Select an ingredient for every recipe line")
            if ingredient_id in seen:
                raise ValidationError("A recipe cannot contain duplicate ingredient rows")
            seen.add(ingredient_id)
            ingredient = self.ingredient_repository.get(ingredient_id)
            if ingredient is None:
                raise ValidationError("Select an existing ingredient for every recipe line")
            if ingredient["status"] != "Active":
                raise ValidationError("Inactive ingredients cannot be added to or saved in a recipe")
            unit = line.get("unit", ingredient["base_unit"])
            if unit_dimension(unit) != unit_dimension(ingredient["base_unit"]):
                raise ValidationError(f"{unit} is not compatible with ingredient unit {ingredient['base_unit']}")
            quantity_micro = quantity_to_micro(line.get("quantity"), unit)
            validated.append({"ingredient_id": ingredient_id, "quantity_micro": quantity_micro, "unit": unit})
        return product_id, instructions, validated

    def list_recipes(self):
        return self.repository.list_all()

    def get_recipe(self, recipe_id):
        row = self.repository.get(recipe_id)
        if row is None:
            raise NotFoundError("Recipe was not found")
        return row

    def create_recipe(self, product_id, instructions, lines):
        values = self._validated(product_id, instructions, lines)
        try:
            return self.repository.create(*values)
        except sqlite3.IntegrityError as error:
            if "UNIQUE" in str(error).upper():
                raise ConflictError("This product already has a recipe") from error
            raise

    def update_recipe(self, recipe_id, product_id, instructions, lines):
        values = self._validated(product_id, instructions, lines)
        try:
            self.repository.update(recipe_id, *values)
        except sqlite3.IntegrityError as error:
            if "UNIQUE" in str(error).upper():
                raise ConflictError("This product already has a recipe") from error
            raise

    def delete_recipe(self, recipe_id):
        if not self.repository.delete(recipe_id):
            raise NotFoundError("Recipe was not found")
