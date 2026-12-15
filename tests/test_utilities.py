import pytest

from juiceflow.utils.errors import report_unexpected_error
from juiceflow.utils.money import MAX_SELLING_PRICE_PAISE, format_money, format_paise_input, parse_rupees_to_paise, validate_paise
from juiceflow.utils.validation import validate_nonempty, validate_optional_text
from juiceflow.ui import components


@pytest.mark.parametrize(("amount", "expected"), [(0, "INR 0.00"), (123456, "INR 1,234.56"), (-5, "-INR 0.05")])
def test_money_formatting_uses_integer_paise(amount, expected):
    assert format_money(amount) == expected


@pytest.mark.parametrize("amount", [1.2, "123", True])
def test_money_rejects_non_integer_values(amount):
    with pytest.raises(TypeError):
        validate_paise(amount)


@pytest.mark.parametrize(("rupees", "expected"), [("1", 100), ("12.3", 1230), ("12.34", 1234)])
def test_rupees_are_parsed_exactly_as_integer_paise(rupees, expected):
    assert parse_rupees_to_paise(rupees) == expected
    assert format_paise_input(expected) == f"{expected // 100}.{expected % 100:02d}"


@pytest.mark.parametrize("rupees", ["0", "-1", "1.234", "1e2", "abc", "1.2.3"])
def test_invalid_rupee_input_is_rejected(rupees):
    with pytest.raises(ValueError):
        parse_rupees_to_paise(rupees)


def test_selling_price_maximum_boundary_and_overflow():
    assert parse_rupees_to_paise("10000000.00") == MAX_SELLING_PRICE_PAISE
    for invalid in ("10000000.01", "999999999999999999999999999999999999999999999999999999999999999999999"):
        with pytest.raises(ValueError):
            parse_rupees_to_paise(invalid)


def test_text_validation_normalizes_and_checks_bounds():
    assert validate_nonempty(" Shop ", "Name", max_length=10) == "Shop"
    assert validate_optional_text(None, "Phone", max_length=10) == ""
    with pytest.raises(ValueError):
        validate_nonempty("  ", "Name", max_length=10)


def test_unexpected_error_message_does_not_expose_details(caplog):
    secret = RuntimeError("password=super-secret")
    message = report_unexpected_error("test action", secret)
    assert "super-secret" not in message
    assert "Something went wrong" in message
    assert "super-secret" in caplog.text


def test_page_header_escapes_dynamic_html(monkeypatch):
    rendered = []
    monkeypatch.setattr(components.st, "markdown", lambda body, **kwargs: rendered.append((body, kwargs)))
    components.render_page_header("<script>alert(1)</script>", "<img src=x onerror=alert(1)>")
    html, options = rendered[0]
    assert "<script>" not in html and "<img" not in html
    assert "&lt;script&gt;" in html and "&lt;img" in html
    assert options["unsafe_allow_html"] is True
