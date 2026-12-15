"""Read-only queries for dashboard, sales, and cash collection reporting."""

from juiceflow.database.connection import connect, get_database_path


class ReportRepository:
    def __init__(self, database_path=None):
        self.database_path = database_path or get_database_path()

    def dashboard(self, business_date):
        connection = connect(self.database_path)
        try:
            counts = connection.execute(
                "SELECT "
                "COALESCE(SUM(CASE WHEN business_date=? AND status!='Cancelled' THEN grand_total_paise ELSE 0 END),0) AS sales_paise, "
                "COALESCE(SUM(CASE WHEN business_date=? THEN 1 ELSE 0 END),0) AS orders_today, "
                "COALESCE(SUM(CASE WHEN status='Preparing' THEN 1 ELSE 0 END),0) AS preparing, "
                "COALESCE(SUM(CASE WHEN status='Ready' THEN 1 ELSE 0 END),0) AS ready, "
                "COALESCE(SUM(CASE WHEN status='Delivered' THEN 1 ELSE 0 END),0) AS delivered "
                "FROM orders", (business_date, business_date),
            ).fetchone()
            cash = connection.execute(
                "SELECT COALESCE(SUM(amount_paise),0) FROM payments "
                "WHERE status='Successful' AND method='Cash' AND substr(recorded_at,1,10)=?",
                (business_date,),
            ).fetchone()[0]
            outstanding = connection.execute(
                "SELECT COALESCE(SUM(o.grand_total_paise-COALESCE(p.collected_paise,0)),0) "
                "FROM orders o LEFT JOIN (SELECT order_id,SUM(amount_paise) collected_paise FROM payments "
                "WHERE status='Successful' GROUP BY order_id) p ON p.order_id=o.order_id "
                "WHERE o.status!='Cancelled'",
            ).fetchone()[0]
            recent = [dict(row) for row in connection.execute(
                "SELECT order_id,business_date,daily_token,order_timestamp,grand_total_paise,status,payment_status "
                "FROM orders ORDER BY created_at DESC,order_id DESC LIMIT 8"
            ).fetchall()]
            for order in recent:
                order['items'] = [dict(row) for row in connection.execute(
                    "SELECT product_name_snapshot,quantity FROM order_items WHERE order_id=? ORDER BY order_item_id",
                    (order['order_id'],),
                ).fetchall()]
            return {
                'sales_paise': int(counts['sales_paise']), 'orders_today': int(counts['orders_today']),
                'cash_collected_paise': int(cash), 'outstanding_paise': int(outstanding),
                'preparing': int(counts['preparing']), 'ready': int(counts['ready']),
                'delivered': int(counts['delivered']), 'recent_orders': recent,
            }
        finally:
            connection.close()

    def sales(self, start_date, end_date):
        connection = connect(self.database_path)
        try:
            summary = connection.execute(
                "SELECT COUNT(*) order_count,COALESCE(SUM(grand_total_paise),0) sales_paise "
                "FROM orders WHERE status!='Cancelled' AND business_date BETWEEN ? AND ?",
                (start_date, end_date),
            ).fetchone()
            daily = [dict(row) for row in connection.execute(
                "SELECT business_date,COUNT(*) order_count,SUM(grand_total_paise) sales_paise FROM orders "
                "WHERE status!='Cancelled' AND business_date BETWEEN ? AND ? "
                "GROUP BY business_date ORDER BY business_date", (start_date, end_date),
            ).fetchall()]
            products = [dict(row) for row in connection.execute(
                "SELECT oi.product_id,oi.product_name_snapshot product_name,SUM(oi.quantity) quantity," 
                "SUM(oi.line_total_paise) revenue_paise FROM order_items oi JOIN orders o ON o.order_id=oi.order_id "
                "WHERE o.status!='Cancelled' AND o.business_date BETWEEN ? AND ? "
                "GROUP BY oi.product_id,oi.product_name_snapshot ORDER BY quantity DESC,revenue_paise DESC,product_name COLLATE NOCASE",
                (start_date, end_date),
            ).fetchall()]
            count = int(summary['order_count'])
            total = int(summary['sales_paise'])
            average = (total + count // 2) // count if count else 0
            return {
                'order_count': count, 'sales_paise': total, 'average_order_value_paise': average,
                'daily': daily, 'products': products,
            }
        finally:
            connection.close()

    def collections(self, start_date, end_date):
        connection = connect(self.database_path)
        try:
            methods = [dict(row) for row in connection.execute(
                "SELECT method,SUM(amount_paise) amount_paise,COUNT(*) payment_count FROM payments "
                "WHERE status='Successful' AND substr(recorded_at,1,10) BETWEEN ? AND ? "
                "GROUP BY method ORDER BY method", (start_date, end_date),
            ).fetchall()]
            daily = [dict(row) for row in connection.execute(
                "SELECT substr(recorded_at,1,10) collection_date,method,SUM(amount_paise) amount_paise,COUNT(*) payment_count "
                "FROM payments WHERE status='Successful' AND substr(recorded_at,1,10) BETWEEN ? AND ? "
                "GROUP BY substr(recorded_at,1,10),method ORDER BY collection_date,method", (start_date, end_date),
            ).fetchall()]
            orders = [dict(row) for row in connection.execute(
                "SELECT o.order_id,o.business_date,o.daily_token,o.status,o.grand_total_paise," 
                "COALESCE(p.collected_paise,0) collected_paise, "
                "o.grand_total_paise-COALESCE(p.collected_paise,0) outstanding_paise "
                "FROM orders o LEFT JOIN (SELECT order_id,SUM(amount_paise) collected_paise FROM payments "
                "WHERE status='Successful' GROUP BY order_id) p ON p.order_id=o.order_id "
                "WHERE o.status!='Cancelled' AND o.business_date BETWEEN ? AND ? "
                "AND o.grand_total_paise>COALESCE(p.collected_paise,0) "
                "ORDER BY o.business_date DESC,o.daily_token DESC", (start_date, end_date),
            ).fetchall()]
            cash = next((row for row in methods if row['method'] == 'Cash'), {'amount_paise': 0, 'payment_count': 0})
            non_cash = [row for row in methods if row['method'] != 'Cash']
            return {
                'cash_paise': int(cash['amount_paise']), 'cash_payment_count': int(cash['payment_count']),
                'non_cash_paise': sum(int(row['amount_paise']) for row in non_cash),
                'non_cash_payment_count': sum(int(row['payment_count']) for row in non_cash),
                'total_paise': sum(int(row['amount_paise']) for row in methods),
                'payment_count': sum(int(row['payment_count']) for row in methods),
                'methods': methods, 'daily': daily, 'outstanding_orders': orders,
                'outstanding_paise': sum(int(row['outstanding_paise']) for row in orders),
                'partially_paid_count': sum(int(row['collected_paise']) > 0 for row in orders),
                'unpaid_count': sum(int(row['collected_paise']) == 0 for row in orders),
            }
        finally:
            connection.close()
