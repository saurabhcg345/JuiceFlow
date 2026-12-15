"""Protect POS order placement from duplicate submission retries."""

VERSION = 10
NAME = "pos_idempotency"


def up(connection):
    connection.execute("ALTER TABLE orders ADD COLUMN idempotency_key TEXT NOT NULL DEFAULT ''")
    connection.execute(
        "CREATE UNIQUE INDEX idx_orders_idempotency_key ON orders(idempotency_key) "
        "WHERE idempotency_key != ''"
    )
    connection.execute(
        "CREATE TRIGGER orders_require_idempotency_key BEFORE INSERT ON orders "
        "WHEN length(trim(NEW.idempotency_key)) = 0 "
        "BEGIN SELECT RAISE(ABORT, 'order request key is required'); END"
    )
    connection.execute(
        "CREATE TRIGGER orders_idempotency_key_immutable BEFORE UPDATE ON orders "
        "WHEN NEW.idempotency_key IS NOT OLD.idempotency_key "
        "BEGIN SELECT RAISE(ABORT, 'order request keys are immutable'); END"
    )
    connection.execute(
        "CREATE TRIGGER orders_no_replace BEFORE INSERT ON orders WHEN "
        "EXISTS(SELECT 1 FROM orders WHERE business_date=NEW.business_date AND daily_token=NEW.daily_token) OR "
        "(NEW.idempotency_key != '' AND EXISTS(SELECT 1 FROM orders WHERE idempotency_key=NEW.idempotency_key)) "
        "BEGIN SELECT RAISE(ABORT, 'orders are retained'); END"
    )
