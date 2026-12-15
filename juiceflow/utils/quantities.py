"""Exact inventory quantity parsing and unit conversion helpers."""

from decimal import Decimal, InvalidOperation, localcontext
from numbers import Integral
import re

from juiceflow.utils.errors import ValidationError


UNIT_FACTORS = {
    "kg": ("mass", 1_000_000_000),
    "gram": ("mass", 1_000_000),
    "litre": ("volume", 1_000_000),
    "ml": ("volume", 1_000),
    "piece": ("count", 1_000_000),
}
MAX_QUANTITY_MICRO = 9_000_000_000_000_000
_QUANTITY_RE = re.compile(r"^\d+(?:\.\d{1,6})?$")


def unit_dimension(unit: str) -> str:
    try:
        return UNIT_FACTORS[unit][0]
    except KeyError as error:
        raise ValidationError("Select a supported unit") from error


def quantity_to_micro(value, unit: str, *, allow_zero: bool = False) -> int:
    """Parse a decimal quantity and return integer micro-units in its dimension."""
    if not isinstance(value, (str, int, Decimal)) or isinstance(value, bool):
        raise ValidationError("Enter a valid quantity")
    text = str(value).strip()
    if len(text) > 32 or not _QUANTITY_RE.fullmatch(text):
        raise ValidationError("Enter a quantity with up to six decimal places")
    dimension, factor = UNIT_FACTORS.get(unit, (None, None))
    if dimension is None:
        raise ValidationError("Select a supported unit")
    try:
        amount = Decimal(text)
        with localcontext() as context:
            context.prec = max(28, len(text) + len(str(factor)) + 2)
            micro = amount * factor
    except InvalidOperation as error:
        raise ValidationError("Enter a valid quantity") from error
    if micro != micro.to_integral_value():
        raise ValidationError("Quantity cannot be represented precisely in the selected unit")
    result = int(micro)
    if result < 0 or (result == 0 and not allow_zero):
        raise ValidationError("Quantity must be greater than zero")
    if result > MAX_QUANTITY_MICRO:
        raise ValidationError("Quantity exceeds the supported inventory limit")
    return result


def format_quantity(micro: int, unit: str, *, places: int = 6) -> str:
    factor = UNIT_FACTORS[unit][1]
    value = Decimal(micro) / Decimal(factor)
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return text or "0"


def unit_options_for(base_unit: str) -> tuple[str, ...]:
    dimension = unit_dimension(base_unit)
    return tuple(unit for unit, (candidate_dimension, _) in UNIT_FACTORS.items() if candidate_dimension == dimension)


def convert_micro_units(micro: int, from_unit: str, to_unit: str) -> int:
    """Keep a canonical micro-unit quantity unchanged across compatible display units.

    ``quantity_to_micro`` already stores mass as micrograms, volume as microlitres,
    and count as micro-pieces. Converting kg to gram therefore changes the display
    divisor, not the canonical integer.
    """
    if isinstance(micro, bool) or not isinstance(micro, Integral) or micro < 0:
        raise ValidationError("Quantity must be a non-negative integer micro-unit value")
    if unit_dimension(from_unit) != unit_dimension(to_unit):
        raise ValidationError(f"{from_unit} is not compatible with {to_unit}")
    return int(micro)
