"""Persist POS orders, immutable line/recipe snapshots, and payments."""

VERSION = 5
NAME = "orders_pos"


def up(connection):
    connection.execute("CREATE TABLE orders (order_id INTEGER PRIMARY KEY AUTOINCREMENT, business_date TEXT NOT NULL CHECK(length(business_date)=10), daily_token INTEGER NOT NULL CHECK(daily_token > 0), order_timestamp TEXT NOT NULL, subtotal_paise INTEGER NOT NULL CHECK(typeof(subtotal_paise)='integer' AND subtotal_paise >= 0), grand_total_paise INTEGER NOT NULL CHECK(typeof(grand_total_paise)='integer' AND grand_total_paise >= 0), status TEXT NOT NULL CHECK(status IN ('Preparing','Ready','Delivered','Cancelled')), payment_choice TEXT NOT NULL CHECK(payment_choice IN ('Immediate','At pickup')), payment_status TEXT NOT NULL CHECK(payment_status IN ('Pending','Paid')), created_at TEXT NOT NULL, UNIQUE(business_date,daily_token), CHECK(payment_status != 'Paid' OR payment_choice='Immediate'))")
    connection.execute("CREATE TABLE order_items (order_item_id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE RESTRICT, product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT, product_name_snapshot TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity > 0), unit_price_paise INTEGER NOT NULL CHECK(typeof(unit_price_paise)='integer' AND unit_price_paise >= 0), line_total_paise INTEGER NOT NULL CHECK(typeof(line_total_paise)='integer' AND line_total_paise >= 0))")
    connection.execute("CREATE TABLE order_ingredient_consumption (consumption_id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE RESTRICT, order_item_id INTEGER NOT NULL REFERENCES order_items(order_item_id) ON DELETE RESTRICT, ingredient_id INTEGER NOT NULL REFERENCES ingredients(ingredient_id) ON DELETE RESTRICT, ingredient_name_snapshot TEXT NOT NULL, consumed_quantity_micro INTEGER NOT NULL CHECK(typeof(consumed_quantity_micro)='integer' AND consumed_quantity_micro > 0), unit_snapshot TEXT NOT NULL CHECK(unit_snapshot IN ('kg','gram','litre','ml','piece')))")
    connection.execute("CREATE TABLE order_status_history (history_id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE RESTRICT, previous_status TEXT, new_status TEXT NOT NULL, changed_at TEXT NOT NULL)")
    connection.execute("CREATE TABLE payments (payment_id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE RESTRICT, amount_paise INTEGER NOT NULL CHECK(typeof(amount_paise)='integer' AND amount_paise > 0), method TEXT NOT NULL CHECK(method IN ('Cash','UPI')), status TEXT NOT NULL CHECK(status='Successful'), recorded_at TEXT NOT NULL)")
    connection.execute("CREATE INDEX idx_orders_business_date ON orders(business_date,daily_token)")
    connection.execute("CREATE INDEX idx_order_items_order ON order_items(order_id)")
    connection.execute("CREATE INDEX idx_order_consumption_order ON order_ingredient_consumption(order_id)")
    connection.execute("CREATE TRIGGER orders_no_update_snapshots BEFORE UPDATE ON orders WHEN "
        "NEW.order_id IS NOT OLD.order_id OR NEW.business_date IS NOT OLD.business_date OR NEW.daily_token IS NOT OLD.daily_token OR "
        "NEW.order_timestamp IS NOT OLD.order_timestamp OR NEW.subtotal_paise IS NOT OLD.subtotal_paise OR NEW.grand_total_paise IS NOT OLD.grand_total_paise OR "
        "NEW.payment_choice IS NOT OLD.payment_choice OR NEW.created_at IS NOT OLD.created_at OR "
        "(NEW.payment_status='Paid' AND NOT EXISTS(SELECT 1 FROM payments WHERE order_id=OLD.order_id AND status='Successful')) "
        "BEGIN SELECT RAISE(ABORT, 'order snapshots are immutable and paid orders require a payment'); END")
    connection.execute("CREATE TRIGGER orders_paid_insert_guard BEFORE INSERT ON orders WHEN NEW.payment_status='Paid' "
        "BEGIN SELECT RAISE(ABORT, 'paid orders require a successful payment record'); END")
    for table in ("order_items", "order_ingredient_consumption", "order_status_history", "payments"):
        connection.execute(f"CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, 'order history is immutable'); END")
        connection.execute(f"CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, 'order history is retained'); END")
