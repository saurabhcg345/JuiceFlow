"""Shop configuration use cases."""

from dataclasses import dataclass
from zoneinfo import available_timezones

from juiceflow.database.repositories import SettingsRepository
from juiceflow.utils.errors import ValidationError
from juiceflow.settings_defaults import SUPPORTED_CURRENCIES
from juiceflow.utils.validation import validate_nonempty, validate_optional_text


@dataclass(frozen=True)
class ShopConfiguration:
    shop_name: str
    shop_phone: str
    shop_address: str
    currency_code: str
    timezone: str


class SettingsService:
    def __init__(self, repository: SettingsRepository | None = None):
        self.repository = repository or SettingsRepository()

    def get_shop_configuration(self) -> ShopConfiguration:
        values = self.repository.get_all()
        return ShopConfiguration(**values)

    def save_shop_configuration(self, configuration: ShopConfiguration) -> None:
        values = {
            "shop_name": validate_nonempty(configuration.shop_name, "Shop name", max_length=120),
            "shop_phone": validate_optional_text(configuration.shop_phone, "Shop phone", max_length=40),
            "shop_address": validate_optional_text(configuration.shop_address, "Shop address", max_length=300),
            "currency_code": validate_nonempty(configuration.currency_code, "Currency code", max_length=3).upper(),
            "timezone": validate_nonempty(configuration.timezone, "Timezone", max_length=80),
        }
        if values["currency_code"] not in SUPPORTED_CURRENCIES:
            raise ValidationError("Select a supported currency code")
        if values["timezone"] not in available_timezones():
            raise ValidationError("Select a supported IANA timezone")
        self.repository.update_many(values)

    def reset_shop_configuration(self) -> None:
        self.repository.reset_defaults()
