"""Indexes for payment-date reports and the recent-order dashboard list."""

VERSION = 9
NAME = "reporting_indexes"


def up(connection):
    connection.execute(
        "CREATE INDEX idx_payments_recorded_date "
        "ON payments(substr(recorded_at,1,10),payment_id)"
    )
    connection.execute("CREATE INDEX idx_orders_created_at ON orders(created_at DESC,order_id DESC)")
