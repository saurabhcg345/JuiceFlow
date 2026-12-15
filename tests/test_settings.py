import sqlite3

import pytest

from juiceflow.database.connection import connect
from juiceflow.database.repositories import SettingsRepository
from juiceflow.settings_defaults import SHOP_SETTING_DEFAULTS
from juiceflow.services.settings import SettingsService, ShopConfiguration
from juiceflow.utils.errors import ValidationError


def test_default_shop_configuration_is_loaded(database_path):
    config = SettingsService(SettingsRepository(database_path)).get_shop_configuration()
    assert config.shop_name == "JuiceFlow Shop"
    assert config.currency_code == "INR"
    assert config.timezone == "Asia/Kolkata"


def test_shop_configuration_can_be_updated(database_path):
    service = SettingsService(SettingsRepository(database_path))
    service.save_shop_configuration(ShopConfiguration("Sunny Sips", "", "Main Road", "inr", "Asia/Kolkata"))
    saved = service.get_shop_configuration()
    assert saved.shop_name == "Sunny Sips"
    assert saved.currency_code == "INR"
    assert saved.shop_phone == ""


def test_invalid_settings_are_rejected_without_partial_update(database_path):
    service = SettingsService(SettingsRepository(database_path))
    before = service.get_shop_configuration()
    invalid = ShopConfiguration("Changed", "", "", "RUPEES", "Asia/Kolkata")
    with pytest.raises(ValidationError):
        service.save_shop_configuration(invalid)
    assert service.get_shop_configuration() == before


def test_invalid_currency_is_rejected(database_path):
    service = SettingsService(SettingsRepository(database_path))
    config = service.get_shop_configuration()
    invalid = ShopConfiguration(config.shop_name, config.shop_phone, config.shop_address, "XYZ", config.timezone)
    with pytest.raises(ValidationError):
        service.save_shop_configuration(invalid)


def test_invalid_timezone_is_rejected(database_path):
    service = SettingsService(SettingsRepository(database_path))
    config = service.get_shop_configuration()
    invalid = ShopConfiguration(config.shop_name, config.shop_phone, config.shop_address, config.currency_code, "Mars/Olympus")
    with pytest.raises(ValidationError):
        service.save_shop_configuration(invalid)


def test_reset_restores_all_five_defaults(database_path):
    repository = SettingsRepository(database_path)
    service = SettingsService(repository)
    service.save_shop_configuration(ShopConfiguration("Changed", "555", "New address", "USD", "UTC"))
    service.reset_shop_configuration()
    assert repository.get_all() == SHOP_SETTING_DEFAULTS


def test_reset_is_atomic_when_a_setting_update_fails(database_path):
    repository = SettingsRepository(database_path)
    service = SettingsService(repository)
    service.save_shop_configuration(ShopConfiguration("Changed", "555", "New address", "USD", "UTC"))
    connection = connect(database_path)
    try:
        connection.execute(
            "CREATE TRIGGER reject_timezone_reset BEFORE UPDATE ON app_settings "
            "WHEN OLD.key='timezone' BEGIN SELECT RAISE(ABORT, 'blocked'); END"
        )
    finally:
        connection.close()
    before = repository.get_all()
    with pytest.raises(sqlite3.IntegrityError):
        service.reset_shop_configuration()
    assert repository.get_all() == before
import sqlite3

import pytest

