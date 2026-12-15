import sqlite3

import pytest

from juiceflow.database.catalog_repositories import CategoryRepository, ProductRepository
from juiceflow.database.connection import connect
from juiceflow.database.inventory_repositories import IngredientRepository, RecipeRepository
from juiceflow.database.migrations import run_migrations
from juiceflow.database.order_repository import OrderRepository
from juiceflow.services.categories import CategoryService
from juiceflow.services.ingredients import IngredientService
from juiceflow.services.orders import OrderService
from juiceflow.services.products import ProductService
from juiceflow.services.recipes import RecipeService
from juiceflow.utils.errors import ValidationError


def _menu(path):
    categories = CategoryRepository(path)
    products = ProductRepository(path)
    ingredients = IngredientRepository(path)
    category_id = CategoryService(categories).create_category('Juices')
    product_id = ProductService(products, categories).create_product('Mango Juice', category_id, '', 10000)
    ingredient_id = IngredientService(ingredients).create_ingredient('Mango', base_unit='kg', opening_stock='2')
    recipes = RecipeService(RecipeRepository(path), ingredients, products)
    recipes.create_recipe(product_id, '', [{'ingredient_id': ingredient_id, 'quantity': '0.25', 'unit': 'kg'}])
    return product_id, ingredient_id


def test_queue_transitions_partial_settlement_and_atomic_rollback(database_path):
    product_id, ingredient_id = _menu(database_path)
    service = OrderService(OrderRepository(database_path))
    order = service.place_order({product_id: 2}, 'At pickup', 'Asia/Kolkata', 'queue-first')
    queue = service.list_orders('Preparing')
    assert len(queue) == 1 and queue[0]['items'][0]['quantity'] == 2
    assert queue[0]['payment_status'] == 'Pending'
    assert queue[0]['payments'] == [] and queue[0]['outstanding_paise'] == 20000

    service.change_status(order['order_id'], 'Ready')
    service.change_status(order['order_id'], 'Delivered')
    with pytest.raises(ValidationError, match='Cannot change'):
        service.change_status(order['order_id'], 'Ready')
    history = service.status_history(order['order_id'])
    assert [row['new_status'] for row in history] == ['Preparing', 'Ready', 'Delivered']

    partial = service.collect_payment(order['order_id'], 7500, 'cash-request-1')
    assert partial['payment_status'] == 'Partially Paid'
    assert partial['collected_paise'] == 7500 and partial['outstanding_paise'] == 12500
    assert partial['duplicate'] is False
    replay = service.collect_payment(order['order_id'], 7500, 'cash-request-1')
    assert replay['duplicate'] is True and replay['collected_paise'] == 7500
    with pytest.raises(ValidationError, match='already used'):
        service.collect_payment(order['order_id'], 7000, 'cash-request-1')
    connection = connect(database_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO payments(order_id,amount_paise,method,status,recorded_at,payment_reference,idempotency_key) VALUES (?,7500,'Cash','Successful','2026-01-01T10:00:00+05:30','','cash-request-1')", (order['order_id'],))
        with pytest.raises(sqlite3.IntegrityError, match='append-only'):
            connection.execute("INSERT OR REPLACE INTO payments(order_id,amount_paise,method,status,recorded_at,payment_reference,idempotency_key) VALUES (?,7500,'Cash','Successful','2026-01-01T10:00:00+05:30','','cash-request-1')", (order['order_id'],))
        with pytest.raises(sqlite3.IntegrityError, match='exceeds'):
            connection.execute("INSERT INTO payments(order_id,amount_paise,method,status,recorded_at,payment_reference,idempotency_key) VALUES (?,20001,'Cash','Successful','2026-01-01T10:00:00+05:30','','cash-over-db')", (order['order_id'],))
    finally:
        connection.close()
    queue = service.list_orders('Delivered')[0]
    assert queue['payment_status'] == 'Partially Paid'
    assert queue['outstanding_paise'] == 12500
    with pytest.raises(ValidationError, match='exceeds'):
        service.collect_payment(order['order_id'], 12501, 'cash-over')

    second_partial = service.collect_payment(order['order_id'], 7500, 'cash-request-2')
    assert second_partial['payment_status'] == 'Partially Paid' and second_partial['outstanding_paise'] == 5000

    connection = connect(database_path)
    try:
        connection.execute("CREATE TRIGGER force_payment_update_failure BEFORE UPDATE ON orders WHEN NEW.payment_status != OLD.payment_status BEGIN SELECT RAISE(ABORT,'forced update failure'); END")
    finally:
        connection.close()
    with pytest.raises(sqlite3.IntegrityError, match='forced update failure'):
        service.collect_payment(order['order_id'], 5000, 'cash-final')
    connection = connect(database_path)
    try:
        assert connection.execute('SELECT COUNT(*) FROM payments WHERE order_id=?', (order['order_id'],)).fetchone()[0] == 2
        assert connection.execute('SELECT payment_status FROM orders WHERE order_id=?', (order['order_id'],)).fetchone()[0] == 'Partially Paid'
        connection.execute('DROP TRIGGER force_payment_update_failure')
    finally:
        connection.close()

    final = service.collect_payment(order['order_id'], 5000, 'cash-final')
    assert final['payment_status'] == 'Paid' and final['outstanding_paise'] == 0
    payments = service.payment_history(order['order_id'])
    assert [(row['amount_paise'], row['method'], row['payment_reference']) for row in payments] == [
        (7500, 'Cash', ''), (7500, 'Cash', ''), (5000, 'Cash', '')
    ]


def test_queue_cancellation_requires_reason_and_records_history(database_path):
    product_id, ingredient_id = _menu(database_path)
    service = OrderService(OrderRepository(database_path))
    order = service.place_order({product_id: 1}, 'At pickup', 'Asia/Kolkata', 'queue-cancel')
    with pytest.raises(ValidationError, match='reason'):
        service.change_status(order['order_id'], 'Cancelled')
    service.change_status(order['order_id'], 'Cancelled', 'Customer changed mind')
    assert service.status_history(order['order_id'])[-1]['reason'] == 'Customer changed mind'
    connection = connect(database_path)
    try:
        assert connection.execute("SELECT SUM(CASE direction WHEN 'IN' THEN quantity_micro ELSE -quantity_micro END) FROM stock_movements WHERE ingredient_id=?", (ingredient_id,)).fetchone()[0] == 2_000_000_000
        assert connection.execute("SELECT movement_type,reason FROM stock_movements WHERE movement_type='Reversal' AND reference_type='movement'").fetchone()[0] == 'Reversal'
    finally:
        connection.close()


def test_paid_order_cannot_be_cancelled_without_settlement_workflow(database_path):
    product_id, _ = _menu(database_path)
    service = OrderService(OrderRepository(database_path))
    order = service.place_order({product_id: 1}, 'Immediate', 'Asia/Kolkata', 'queue-paid')
    with pytest.raises(ValidationError, match='collected payments'):
        service.change_status(order['order_id'], 'Cancelled', 'Customer changed mind')
    assert service.list_orders('Preparing')[0]['status'] == 'Preparing'
    assert service.status_history(order['order_id'])[-1]['new_status'] == 'Preparing'


def test_v8_migration_preserves_legacy_upi_and_blocks_new_upi(tmp_path, monkeypatch):
    import juiceflow.database.migrations as migrations

    all_migrations = migrations._migration_modules
    monkeypatch.setattr(migrations, '_migration_modules', lambda: [m for m in all_migrations() if m.VERSION <= 7])
    path = tmp_path / 'v7-order.sqlite3'
    assert run_migrations(path) == 7
    product_id, ingredient_id = _menu(path)
    connection = connect(path)
    try:
        connection.execute("INSERT INTO orders(business_date,daily_token,order_timestamp,subtotal_paise,grand_total_paise,status,payment_choice,payment_status,created_at) VALUES ('2026-01-01',1,'2026-01-01T10:00:00+05:30',10000,10000,'Preparing','Immediate','Pending','2026-01-01T10:00:00+05:30')")
        legacy_order_id = connection.execute('SELECT last_insert_rowid()').fetchone()[0]
        connection.execute("INSERT INTO order_items(order_id,product_id,product_name_snapshot,quantity,unit_price_paise,line_total_paise) VALUES (?,?,?,1,10000,10000)", (legacy_order_id, product_id, 'Mango Juice'))
        connection.execute("INSERT INTO order_status_history(order_id,previous_status,new_status,changed_at) VALUES (?,NULL,'Preparing','2026-01-01T10:00:00+05:30')", (legacy_order_id,))
        connection.execute("INSERT INTO payments(order_id,amount_paise,method,status,recorded_at,payment_reference) VALUES (?,10000,'UPI','Successful','2026-01-01T10:00:00+05:30','legacy-online-ref')", (legacy_order_id,))
        connection.execute("UPDATE orders SET payment_status='Paid' WHERE order_id=?", (legacy_order_id,))
        before_order = tuple(connection.execute('SELECT order_id,business_date,daily_token,subtotal_paise,grand_total_paise,status,payment_choice,payment_status FROM orders WHERE order_id=?', (legacy_order_id,)).fetchone())
        before_payment = tuple(connection.execute('SELECT order_id,amount_paise,method,status,recorded_at,payment_reference FROM payments WHERE order_id=?', (legacy_order_id,)).fetchone())
        before_history = [tuple(row) for row in connection.execute('SELECT order_id,previous_status,new_status,changed_at FROM order_status_history WHERE order_id=? ORDER BY history_id', (legacy_order_id,))]
        before_stock = [tuple(row) for row in connection.execute('SELECT * FROM stock_movements WHERE ingredient_id=? ORDER BY movement_id', (ingredient_id,))]
    finally:
        connection.close()

    monkeypatch.setattr(migrations, '_migration_modules', all_migrations)
    assert run_migrations(path) == 10
    connection = connect(path)
    try:
        assert tuple(connection.execute('SELECT order_id,business_date,daily_token,subtotal_paise,grand_total_paise,status,payment_choice,payment_status FROM orders WHERE order_id=?', (legacy_order_id,)).fetchone()) == before_order
        assert tuple(connection.execute('SELECT order_id,amount_paise,method,status,recorded_at,payment_reference FROM payments WHERE order_id=?', (legacy_order_id,)).fetchone()) == before_payment
        assert [tuple(row) for row in connection.execute('SELECT order_id,previous_status,new_status,changed_at FROM order_status_history WHERE order_id=? ORDER BY history_id', (legacy_order_id,))] == before_history
        assert [tuple(row) for row in connection.execute('SELECT * FROM stock_movements WHERE ingredient_id=? ORDER BY movement_id', (ingredient_id,))] == before_stock
        assert connection.execute('PRAGMA foreign_key_check').fetchall() == []
    finally:
        connection.close()

    service = OrderService(OrderRepository(path))
    pickup_order = service.place_order({product_id: 1}, 'At pickup', 'Asia/Kolkata', 'queue-direct')
    connection = connect(path)
    try:
        with pytest.raises(sqlite3.IntegrityError, match='only cash'):
            connection.execute("INSERT INTO payments(order_id,amount_paise,method,status,recorded_at,payment_reference,idempotency_key) VALUES (?,1,'UPI','Successful','2026-01-01T10:00:00+05:30','','test-upi')", (pickup_order['order_id'],))
        connection.execute("INSERT INTO payments(order_id,amount_paise,method,status,recorded_at,payment_reference,idempotency_key) VALUES (?,1000,'Cash','Successful','2026-01-01T10:00:00+05:30','','direct-cash-test')", (pickup_order['order_id'],))
        assert connection.execute('SELECT payment_status FROM orders WHERE order_id=?', (pickup_order['order_id'],)).fetchone()[0] == 'Partially Paid'
    finally:
        connection.close()
