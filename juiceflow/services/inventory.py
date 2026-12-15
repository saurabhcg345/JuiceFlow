"""Stock purchasing, movements, reversals, and inventory dashboard use cases."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
import re

from juiceflow.database.inventory_repositories import InventoryRepository, IngredientRepository
from juiceflow.database.catalog_repositories import SupplierRepository
from juiceflow.utils.errors import NotFoundError, ValidationError
from juiceflow.utils.quantities import UNIT_FACTORS, quantity_to_micro, unit_dimension
from juiceflow.utils.validation import validate_nonempty, validate_optional_text


MOVEMENT_TYPES = ("Opening", "Purchase", "Wastage", "Adjustment", "Reversal", "Sale")
MANUAL_MOVEMENT_TYPES = ("Wastage", "Adjustment")
MAX_MONEY_PAISE = (1 << 63) - 1
_MONEY_RE = re.compile(r"^\d+(?:\.\d{1,2})?$")


def parse_unit_cost_paise(value):
    if not isinstance(value, (str, int, Decimal)) or isinstance(value, bool):
        raise ValidationError("Enter a valid unit cost")
    text = str(value).strip()
    if len(text) > 32 or not _MONEY_RE.fullmatch(text):
        raise ValidationError("Enter a unit cost with up to two decimal places")
    try:
        with localcontext() as context:
            context.prec = max(28, len(text) + 3)
            paise = int(Decimal(text) * 100)
    except InvalidOperation as error:
        raise ValidationError("Enter a valid unit cost") from error
    if paise < 0 or paise > MAX_MONEY_PAISE:
        raise ValidationError("Unit cost is outside the supported range")
    return paise


def _validated_date(value):
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as error:
        raise ValidationError("Enter a valid purchase date") from error


class InventoryService:
    def __init__(self, repository=None, ingredient_repository=None, supplier_repository=None):
        self.repository = repository or InventoryRepository()
        database_path = self.repository.database_path
        self.ingredient_repository = ingredient_repository or IngredientRepository(database_path)
        self.supplier_repository = supplier_repository or SupplierRepository(database_path)

    def record_purchase(self, purchase_date, supplier_id, reference_number="", notes="", lines=()):
        if isinstance(supplier_id, bool) or not isinstance(supplier_id, int) or supplier_id <= 0:
            raise ValidationError("Select a valid supplier")
        supplier = self.supplier_repository.get(supplier_id)
        if supplier is None:
            raise ValidationError("Select an existing supplier")
        if supplier["status"] != "Active":
            raise ValidationError("Choose an active supplier for a new purchase")
        purchase_date = _validated_date(purchase_date)
        reference_number = validate_optional_text(reference_number, "Purchase reference", max_length=120)
        notes = validate_optional_text(notes, "Purchase notes", max_length=2000)
        if not isinstance(lines, (list, tuple)) or not lines:
            raise ValidationError("A purchase must contain at least one ingredient line")
        validated_lines = []
        seen = set()
        total_paise = 0
        for line in lines:
            ingredient_id = line.get("ingredient_id")
            if isinstance(ingredient_id, bool) or not isinstance(ingredient_id, int) or ingredient_id <= 0:
                raise ValidationError("Select an ingredient for every purchase line")
            if ingredient_id in seen:
                raise ValidationError("A purchase cannot contain duplicate ingredient rows")
            seen.add(ingredient_id)
            ingredient = self.ingredient_repository.get(ingredient_id)
            if ingredient is None or ingredient["status"] != "Active":
                raise ValidationError("Choose active ingredients for every purchase line")
            unit = line.get("unit", ingredient["base_unit"])
            if unit_dimension(unit) != unit_dimension(ingredient["base_unit"]):
                raise ValidationError(f"{unit} is not compatible with ingredient unit {ingredient['base_unit']}")
            quantity_micro = quantity_to_micro(line.get("quantity"), unit)
            unit_cost_paise = parse_unit_cost_paise(line.get("unit_cost"))
            base_factor = UNIT_FACTORS[ingredient["base_unit"]][1]
            # Round exact rational paise half-up; no binary floating point is used.
            line_total_paise = (quantity_micro * unit_cost_paise + base_factor // 2) // base_factor
            if line_total_paise > MAX_MONEY_PAISE - total_paise:
                raise ValidationError("Purchase total is outside the supported range")
            total_paise += line_total_paise
            validated_lines.append({
                "ingredient_id": ingredient_id, "quantity_micro": quantity_micro, "unit": unit,
                "unit_cost_paise": unit_cost_paise, "line_total_paise": line_total_paise,
            })
        return self.repository.record_purchase(
            purchase_date, supplier_id, reference_number, notes, total_paise, validated_lines
        )

    def record_wastage(self, ingredient_id, quantity, reason, reference=""):
        return self._record_manual(ingredient_id, "Wastage", "OUT", quantity, reason, reference)

    def adjust_stock(self, ingredient_id, quantity, direction, reason, reference=""):
        if direction not in ("IN", "OUT"):
            raise ValidationError("Select IN or OUT for a stock adjustment")
        return self._record_manual(ingredient_id, "Adjustment", direction, quantity, reason, reference)

    def _record_manual(self, ingredient_id, movement_type, direction, quantity, reason, reference):
        if isinstance(ingredient_id, bool) or not isinstance(ingredient_id, int) or ingredient_id <= 0:
            raise ValidationError("Select a valid ingredient")
        ingredient = self.ingredient_repository.get(ingredient_id)
        if ingredient is None:
            raise ValidationError("Select an existing ingredient")
        quantity_micro = quantity_to_micro(quantity, ingredient["base_unit"])
        reason = validate_nonempty(reason, "Reason", max_length=1000)
        reference = validate_optional_text(reference, "Reference", max_length=120)
        return self.ingredient_repository.add_movement(
            ingredient_id, movement_type, direction, quantity_micro, reference=reference, reason=reason
        )

    def reverse_movement(self, movement_id, reason):
        if isinstance(movement_id, bool) or not isinstance(movement_id, int) or movement_id <= 0:
            raise ValidationError("Select a valid stock movement")
        reason = validate_nonempty(reason, "Reversal reason", max_length=1000)
        return self.ingredient_repository.reverse_movement(movement_id, reason)

    def get_dashboard(self, search="", movement_type=None):
        if movement_type not in MOVEMENT_TYPES:
            movement_type = None
        ingredients, movements = self.repository.dashboard(search, movement_type)
        active = [row for row in ingredients if row["status"] == "Active"]
        return {
            "active_ingredient_count": len(active),
            "stock_item_count": sum(row["stock_micro"] > 0 for row in active),
            "low_stock": [row for row in active if 0 < row["stock_micro"] <= row["minimum_micro"]],
            "out_of_stock": [row for row in active if row["stock_micro"] <= 0],
            "ingredients": ingredients,
            "movements": movements,
        }

    def list_movements(self, search="", movement_type=None):
        if movement_type not in MOVEMENT_TYPES:
            movement_type = None
        return self.repository.list_movements(search, movement_type)

    def list_purchases(self):
        return self.repository.list_purchases()

    def get_purchase(self, purchase_id):
        purchase = self.repository.get_purchase(purchase_id)
        if purchase is None:
            raise NotFoundError("Purchase was not found")
        return purchase
