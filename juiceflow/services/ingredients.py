"""Ingredient master-data use cases and validation."""

from juiceflow.database.inventory_repositories import IngredientRepository
from juiceflow.utils.errors import ConflictError, NotFoundError, ValidationError
from juiceflow.utils.quantities import UNIT_FACTORS, quantity_to_micro
from juiceflow.utils.validation import validate_nonempty, validate_optional_text


STATUSES = ("Active", "Inactive")
UNITS = tuple(UNIT_FACTORS)


class IngredientService:
    def __init__(self, repository=None):
        self.repository = repository or IngredientRepository()

    @staticmethod
    def _validated(name, description, base_unit, opening_stock, minimum_stock, status):
        name = validate_nonempty(name, "Ingredient name", max_length=120)
        description = validate_optional_text(description, "Description", max_length=1000)
        if base_unit not in UNITS:
            raise ValidationError("Select a supported ingredient unit")
        opening_micro = quantity_to_micro(opening_stock, base_unit, allow_zero=True)
        minimum_micro = quantity_to_micro(minimum_stock, base_unit, allow_zero=True)
        if status not in STATUSES:
            raise ValidationError("Select Active or Inactive status")
        return name, description, base_unit, opening_micro, minimum_micro, status

    def list_ingredients(self, search="", status=None, unit=None):
        rows = self.repository.list_all()
        term = (search or "").strip().casefold()
        if term:
            rows = [row for row in rows if term in row["ingredient_name"].casefold() or term in row["description"].casefold()]
        if status in STATUSES:
            rows = [row for row in rows if row["status"] == status]
        if unit in UNITS:
            rows = [row for row in rows if row["base_unit"] == unit]
        return rows

    def get_ingredient(self, ingredient_id):
        row = self.repository.get(ingredient_id)
        if row is None:
            raise NotFoundError("Ingredient was not found")
        return row

    def create_ingredient(self, name, description="", base_unit="kg", opening_stock="0", minimum_stock="0", status="Active"):
        values = self._validated(name, description, base_unit, opening_stock, minimum_stock, status)
        try:
            return self.repository.create(values[0], values[1], values[2], values[3], values[4], values[5])
        except Exception as error:
            if "UNIQUE" in str(error).upper():
                raise ConflictError("An ingredient with this name already exists") from error
            raise

    def update_ingredient(self, ingredient_id, name, description="", base_unit="kg", minimum_stock="0", status="Active"):
        name = validate_nonempty(name, "Ingredient name", max_length=120)
        description = validate_optional_text(description, "Description", max_length=1000)
        if base_unit not in UNITS:
            raise ValidationError("Select a supported ingredient unit")
        minimum_micro = quantity_to_micro(minimum_stock, base_unit, allow_zero=True)
        if status not in STATUSES:
            raise ValidationError("Select Active or Inactive status")
        try:
            updated = self.repository.update(ingredient_id, name, description, base_unit, minimum_micro, status)
        except ConflictError:
            raise
        except Exception as error:
            if "UNIQUE" in str(error).upper():
                raise ConflictError("An ingredient with this name already exists") from error
            raise
        if not updated:
            raise NotFoundError("Ingredient was not found")

    def delete_ingredient(self, ingredient_id):
        deleted = self.repository.delete(ingredient_id)
        if deleted is None:
            raise NotFoundError("Ingredient was not found")
        return deleted
