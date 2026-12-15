"""Money utilities. Monetary values are represented only as integer paise."""

from numbers import Integral
from decimal import Decimal, InvalidOperation, localcontext
import re

from juiceflow.utils.errors import ValidationError

MAX_SELLING_PRICE_PAISE = 1_000_000_000  # INR 10,000,000; below SQLite's signed 64-bit integer limit.


def validate_paise(amount_paise: int) -> int:
    if isinstance(amount_paise, bool) or not isinstance(amount_paise, Integral):
        raise TypeError("Money must be represented as an integer number of paise")
    return int(amount_paise)


def format_money(amount_paise: int, currency_code: str = "INR") -> str:
    paise = validate_paise(amount_paise)
    sign = "-" if paise < 0 else ""
    rupees, remainder = divmod(abs(paise), 100)
    return f"{sign}{currency_code.upper()} {rupees:,}.{remainder:02d}"


def parse_rupees_to_paise(value: str) -> int:
    """Convert a plain rupee amount to paise without binary floating point."""
    if not isinstance(value, str) or not re.fullmatch(r"\d+(?:\.\d{1,2})?", value.strip()):
        raise ValidationError("Enter an amount with up to two decimal places")
    try:
        cleaned = value.strip()
        if len(cleaned) > 64:
            raise ValidationError("Selling price cannot exceed INR 10,000,000.00")
        amount = Decimal(cleaned)
        with localcontext() as context:
            context.prec = max(28, len(cleaned) + 3)
            paise = int(amount * 100)
    except InvalidOperation as error:
        raise ValidationError("Enter a valid amount") from error
    if paise <= 0:
        raise ValidationError("Selling price must be greater than zero")
    if paise > MAX_SELLING_PRICE_PAISE:
        raise ValidationError("Selling price cannot exceed INR 10,000,000.00")
    return paise


def format_paise_input(amount_paise: int) -> str:
    paise = validate_paise(amount_paise)
    if paise < 0:
        raise ValueError("Selling price cannot be negative")
    rupees, remainder = divmod(paise, 100)
    return f"{rupees}.{remainder:02d}"
