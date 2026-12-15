"""Initial and reset values for the required shop configuration."""

SHOP_SETTING_DEFAULTS = {
    "shop_name": "JuiceFlow Shop",
    "shop_phone": "",
    "shop_address": "",
    "currency_code": "INR",
    "timezone": "Asia/Kolkata",
}

SUPPORTED_CURRENCIES = frozenset(
    {"INR", "USD", "EUR", "GBP", "AUD", "CAD", "SGD", "AED", "JPY", "CNY", "NZD", "CHF"}
)
