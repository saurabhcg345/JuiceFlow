"""Restrict new payments to cash and make successful collections idempotent."""

VERSION = 8
NAME = "cash_payment_idempotency"


def up(connection):
    # Existing records keep their original method, amount, reference, and timestamp.
    connection.execute("ALTER TABLE payments ADD COLUMN idempotency_key TEXT NOT NULL DEFAULT ''")
    connection.execute(
        "CREATE UNIQUE INDEX idx_payments_order_idempotency ON payments(order_id,idempotency_key) "
        "WHERE idempotency_key != ''"
    )
    connection.execute(
        "CREATE TRIGGER payments_cash_only BEFORE INSERT ON payments WHEN NEW.method != 'Cash' "
        "BEGIN SELECT RAISE(ABORT, 'only cash payments are supported'); END"
    )
    connection.execute(
        "CREATE TRIGGER payments_require_idempotency_key BEFORE INSERT ON payments "
        "WHEN length(trim(NEW.idempotency_key)) = 0 "
        "BEGIN SELECT RAISE(ABORT, 'payment idempotency key is required'); END"
    )
    connection.execute(
        "CREATE TRIGGER payments_no_replace BEFORE INSERT ON payments WHEN "
        "EXISTS(SELECT 1 FROM payments WHERE payment_id=NEW.payment_id) OR "
        "(NEW.idempotency_key != '' AND EXISTS(SELECT 1 FROM payments "
        "WHERE order_id=NEW.order_id AND idempotency_key=NEW.idempotency_key)) "
        "BEGIN SELECT RAISE(ABORT, 'payments are append-only'); END"
    )
    # This trigger couples every successful payment row to the order's balance
    # state. Any failure aborts the INSERT statement and its enclosing transaction.
    connection.execute(
        "CREATE TRIGGER payments_sync_order_status AFTER INSERT ON payments BEGIN "
        "UPDATE orders SET payment_status=CASE "
        "WHEN (SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=NEW.order_id AND status='Successful') >= grand_total_paise THEN 'Paid' "
        "WHEN (SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=NEW.order_id AND status='Successful') > 0 THEN 'Partially Paid' "
        "ELSE 'Pending' END WHERE order_id=NEW.order_id; END"
    )
