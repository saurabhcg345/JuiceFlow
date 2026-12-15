"""Enable pay-at-pickup settlement and partial payments."""

VERSION = 7
NAME = "queue_payments"
FOREIGN_KEYS_OFF = True


def up(connection):
    connection.execute("ALTER TABLE payments ADD COLUMN payment_reference TEXT NOT NULL DEFAULT ''")
    connection.execute("CREATE INDEX idx_payments_order_time ON payments(order_id,recorded_at,payment_id)")
    connection.execute("ALTER TABLE order_status_history ADD COLUMN reason TEXT NOT NULL DEFAULT ''")

    # The old CHECK constraint only allowed Pending/Paid and required Immediate
    # for Paid. Replace orders while deferring its existing child references.
    connection.execute("PRAGMA defer_foreign_keys = ON")
    connection.execute(
        "CREATE TABLE orders_new ("
        "order_id INTEGER PRIMARY KEY AUTOINCREMENT, business_date TEXT NOT NULL CHECK(length(business_date)=10), "
        "daily_token INTEGER NOT NULL CHECK(daily_token > 0), order_timestamp TEXT NOT NULL, "
        "subtotal_paise INTEGER NOT NULL CHECK(typeof(subtotal_paise)='integer' AND subtotal_paise >= 0), "
        "grand_total_paise INTEGER NOT NULL CHECK(typeof(grand_total_paise)='integer' AND grand_total_paise >= 0), "
        "status TEXT NOT NULL CHECK(status IN ('Preparing','Ready','Delivered','Cancelled')), "
        "payment_choice TEXT NOT NULL CHECK(payment_choice IN ('Immediate','At pickup')), "
        "payment_status TEXT NOT NULL CHECK(payment_status IN ('Pending','Partially Paid','Paid')), "
        "created_at TEXT NOT NULL, UNIQUE(business_date,daily_token))"
    )
    connection.execute(
        "INSERT INTO orders_new(order_id,business_date,daily_token,order_timestamp,subtotal_paise,grand_total_paise,"
        "status,payment_choice,payment_status,created_at) SELECT order_id,business_date,daily_token,order_timestamp,"
        "subtotal_paise,grand_total_paise,status,payment_choice,payment_status,created_at FROM orders"
    )
    connection.execute("DROP TABLE orders")
    connection.execute("ALTER TABLE orders_new RENAME TO orders")
    connection.execute("CREATE INDEX idx_orders_business_date ON orders(business_date,daily_token)")
    connection.execute(
        "CREATE TRIGGER orders_no_update_snapshots BEFORE UPDATE ON orders WHEN "
        "NEW.order_id IS NOT OLD.order_id OR NEW.business_date IS NOT OLD.business_date OR "
        "NEW.daily_token IS NOT OLD.daily_token OR NEW.order_timestamp IS NOT OLD.order_timestamp OR "
        "NEW.subtotal_paise IS NOT OLD.subtotal_paise OR NEW.grand_total_paise IS NOT OLD.grand_total_paise OR "
        "NEW.payment_choice IS NOT OLD.payment_choice OR NEW.created_at IS NOT OLD.created_at OR "
        "(NEW.payment_status='Pending' AND (SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=OLD.order_id AND status='Successful') != 0) OR "
        "(NEW.payment_status='Partially Paid' AND ((SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=OLD.order_id AND status='Successful') <= 0 OR "
        "(SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=OLD.order_id AND status='Successful') >= OLD.grand_total_paise)) OR "
        "(NEW.payment_status='Paid' AND (SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=OLD.order_id AND status='Successful') < OLD.grand_total_paise) "
        "BEGIN SELECT RAISE(ABORT, 'order snapshots are immutable and payment status must match collections'); END"
    )
    connection.execute(
        "CREATE TRIGGER orders_payment_status_insert_guard BEFORE INSERT ON orders WHEN NEW.payment_status!='Pending' "
        "BEGIN SELECT RAISE(ABORT, 'new orders must begin with pending payment status'); END"
    )
    connection.execute(
        "CREATE TRIGGER orders_no_delete BEFORE DELETE ON orders "
        "BEGIN SELECT RAISE(ABORT, 'orders are retained'); END"
    )
    connection.execute(
        "CREATE TRIGGER payments_collection_limit BEFORE INSERT ON payments WHEN "
        "(SELECT payment_choice FROM orders WHERE order_id=NEW.order_id) NOT IN ('At pickup','Immediate') OR "
        "(SELECT status FROM orders WHERE order_id=NEW.order_id)='Cancelled' OR "
        "(SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=NEW.order_id AND status='Successful') "
        "+ NEW.amount_paise > (SELECT grand_total_paise FROM orders WHERE order_id=NEW.order_id) OR "
        "((SELECT payment_choice FROM orders WHERE order_id=NEW.order_id)='Immediate' AND "
        "((SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=NEW.order_id AND status='Successful') != 0 OR "
        "NEW.amount_paise != (SELECT grand_total_paise FROM orders WHERE order_id=NEW.order_id))) "
        "BEGIN SELECT RAISE(ABORT, 'payment is not allowed or exceeds the outstanding balance'); END"
    )
