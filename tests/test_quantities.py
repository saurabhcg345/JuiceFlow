import pytest

from juiceflow.utils.errors import ValidationError
from juiceflow.utils.quantities import convert_micro_units, format_quantity, quantity_to_micro


@pytest.mark.parametrize(
    ("quantity", "source", "converted", "target", "expected"),
    [
        ("0.25", "kg", "gram", "gram", "250"),
        ("250", "gram", "kg", "kg", "0.25"),
        ("0.25", "litre", "ml", "ml", "250"),
        ("250", "ml", "litre", "litre", "0.25"),
    ],
)
def test_compatible_unit_conversion_preserves_canonical_micro_units(quantity, source, converted, target, expected):
    micro = quantity_to_micro(quantity, source)
    converted_micro = convert_micro_units(micro, source, converted)
    assert converted_micro == micro
    assert format_quantity(converted_micro, target) == expected


def test_conversion_precision_boundary_does_not_round():
    one_microgram = quantity_to_micro("0.000001", "gram")
    assert one_microgram == 1
    assert convert_micro_units(one_microgram, "gram", "kg") == 1
    assert format_quantity(one_microgram, "kg", places=9) == "0.000000001"
    one_microlitre = quantity_to_micro("0.001", "ml")
    assert one_microlitre == 1
    assert convert_micro_units(one_microlitre, "ml", "litre") == 1
    assert format_quantity(one_microlitre, "litre", places=9) == "0.000001"


@pytest.mark.parametrize(
    ("micro", "source", "target"),
    [(1, "kg", "ml"), (1, "stone", "kg"), (1, "kg", "stone"), (-1, "kg", "gram"), (1.5, "kg", "gram")],
)
def test_invalid_or_incompatible_conversion_is_rejected(micro, source, target):
    with pytest.raises(ValidationError):
        convert_micro_units(micro, source, target)
