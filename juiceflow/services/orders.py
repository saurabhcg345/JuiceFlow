"""POS order validation and use cases."""

from datetime import datetime
from numbers import Integral
from zoneinfo import ZoneInfo

from juiceflow.database.order_repository import OrderRepository
from juiceflow.utils.errors import ValidationError
from juiceflow.utils.validation import validate_nonempty, validate_optional_text


class OrderService:
    def __init__(self, repository=None):
        self.repository = repository or OrderRepository()

    def catalog(self):
        return self.repository.catalog()

    def list_orders(self, status=None):
        rows = self.repository.list_orders(status)
        settings = self._settings()
        now = datetime.now(ZoneInfo(settings['timezone']))
        for order in rows:
            placed = datetime.fromisoformat(order['order_timestamp'])
            order['elapsed_seconds'] = max(0, int((now - placed).total_seconds()))
        return rows

    def status_history(self, order_id):
        return self.repository.status_history(order_id)

    def payment_history(self, order_id):
        return self.repository.payment_history(order_id)

    def change_status(self, order_id, new_status, reason=''):
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id <= 0:
            raise ValidationError('Select a valid order.')
        if new_status not in ('Ready', 'Delivered', 'Cancelled'):
            raise ValidationError('Select a valid next status.')
        reason = validate_optional_text(reason, 'Reason', max_length=1000)
        if new_status == 'Cancelled' and not reason:
            raise ValidationError('Enter a reason when cancelling an order.')
        try:
            timestamp = datetime.now(ZoneInfo(self._settings()['timezone'])).isoformat(timespec='seconds')
            self.repository.transition_status(order_id, new_status, reason, timestamp)
        except ValueError as error:
            raise ValidationError(str(error)) from error

    def collect_payment(self, order_id, amount_paise, idempotency_key):
        if isinstance(order_id, bool) or not isinstance(order_id, int) or order_id <= 0:
            raise ValidationError('Select a valid order.')
        if isinstance(amount_paise, bool) or not isinstance(amount_paise, Integral) or amount_paise <= 0:
            raise ValidationError('Payment amount must be a positive integer number of paise.')
        idempotency_key = validate_nonempty(idempotency_key, 'Payment request key', max_length=120)
        try:
            timestamp = datetime.now(ZoneInfo(self._settings()['timezone'])).isoformat(timespec='seconds')
            return self.repository.collect_payment(
                order_id, int(amount_paise), idempotency_key, timestamp,
            )
        except ValueError as error:
            raise ValidationError(str(error)) from error

    def _settings(self):
        from juiceflow.database.repositories import SettingsRepository
        return SettingsRepository(self.repository.database_path).get_all()

    def place_order(self, cart, payment_choice, timezone_name, idempotency_key):
        if payment_choice not in ('Immediate', 'At pickup'):
            raise ValidationError('Select a payment choice.')
        idempotency_key = validate_nonempty(idempotency_key, 'Order request key', max_length=120)
        if not isinstance(cart, dict) or not cart:
            raise ValidationError('Add at least one juice to the cart.')
        clean = {}
        for product_id, quantity in cart.items():
            if isinstance(product_id, bool) or not isinstance(product_id, int) or product_id <= 0:
                raise ValidationError('Cart contains an invalid product.')
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
                raise ValidationError('Item quantities must be positive whole numbers.')
            clean[product_id] = quantity
        try:
            return self.repository.place(clean, payment_choice, timezone_name, idempotency_key)
        except ValueError as error:
            raise ValidationError(str(error)) from error
