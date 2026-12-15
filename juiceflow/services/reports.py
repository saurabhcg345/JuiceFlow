"""Business reporting rules and date-range validation."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from juiceflow.database.inventory_repositories import InventoryRepository
from juiceflow.database.report_repository import ReportRepository
from juiceflow.database.repositories import SettingsRepository
from juiceflow.services.inventory import InventoryService
from juiceflow.utils.errors import ValidationError


def _as_date(value, label):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as error:
        raise ValidationError(f'Enter a valid {label}.') from error


class ReportsService:
    def __init__(self, repository=None, inventory_service=None, settings_repository=None):
        self.repository = repository or ReportRepository()
        database_path = self.repository.database_path
        self.settings_repository = settings_repository or SettingsRepository(database_path)
        self.inventory_service = inventory_service or InventoryService(
            InventoryRepository(database_path),
        )

    def business_today(self):
        timezone_name = self.settings_repository.get_all()['timezone']
        return datetime.now(ZoneInfo(timezone_name)).date()

    def dashboard(self):
        today = self.business_today()
        result = self.repository.dashboard(today.isoformat())
        start = (today - timedelta(days=6)).isoformat()
        result['sales_trend'] = self.repository.sales(start, today.isoformat())['daily']
        result['inventory'] = self.inventory_service.get_dashboard()
        result['business_date'] = today.isoformat()
        return result

    @staticmethod
    def _range(start_date, end_date):
        start = _as_date(start_date, 'start date')
        end = _as_date(end_date, 'end date')
        if start > end:
            raise ValidationError('Start date must be on or before end date.')
        return start.isoformat(), end.isoformat()

    def sales_report(self, start_date, end_date):
        start, end = self._range(start_date, end_date)
        return {'start_date': start, 'end_date': end, **self.repository.sales(start, end)}

    def collections_report(self, start_date, end_date):
        start, end = self._range(start_date, end_date)
        return {'start_date': start, 'end_date': end, **self.repository.collections(start, end)}

    def inventory_summary(self):
        return self.inventory_service.get_dashboard()
