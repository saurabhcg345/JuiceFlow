"""Atomic order placement and POS catalog reads."""

from datetime import datetime
from zoneinfo import ZoneInfo

from juiceflow.database.connection import connect, get_database_path, transaction
from juiceflow.database.inventory_repositories import _insert_movement, _stock_balance

ORDER_STATUSES = ('Preparing', 'Ready', 'Delivered', 'Cancelled')
STATUS_TRANSITIONS = {'Preparing': {'Ready', 'Cancelled'}, 'Ready': {'Delivered'}}


class OrderRepository:
    def __init__(self, database_path=None):
        self.database_path = database_path or get_database_path()

    def catalog(self):
        connection = connect(self.database_path)
        try:
            products = [dict(row) for row in connection.execute(
                "SELECT p.product_id,p.product_name,p.selling_price_paise,p.availability_status,c.category_id,c.category_name "
                "FROM products p JOIN categories c ON c.category_id=p.category_id "
                "WHERE c.status='Active' ORDER BY c.category_name,p.product_name"
            )]
            balances = {row[0]: int(row[1]) for row in connection.execute(
                "SELECT ingredient_id,SUM(CASE direction WHEN 'IN' THEN quantity_micro ELSE -quantity_micro END) "
                "FROM stock_movements GROUP BY ingredient_id")}
            for product in products:
                lines = connection.execute("SELECT ri.ingredient_id,ri.quantity_micro,i.status FROM recipes r "
                    "JOIN recipe_ingredients ri ON ri.recipe_id=r.recipe_id JOIN ingredients i ON i.ingredient_id=ri.ingredient_id "
                    "WHERE r.product_id=?", (product['product_id'],)).fetchall()
                product['orderable'] = product['availability_status']=='Available' and bool(lines) and all(x['status']=='Active' and balances.get(x['ingredient_id'],0)>=x['quantity_micro'] for x in lines)
                product['unavailable_reason'] = '' if product['orderable'] else ('Menu unavailable' if product['availability_status']!='Available' else ('Recipe unavailable' if not lines else 'Insufficient ingredient stock'))
            categories = [dict(row) for row in connection.execute("SELECT category_id,category_name FROM categories WHERE status='Active' ORDER BY category_name")]
            return products, categories
        finally:
            connection.close()

    def list_orders(self, status=None):
        connection = connect(self.database_path)
        try:
            sql = "SELECT * FROM orders"
            params = ()
            if status in ORDER_STATUSES:
                sql += " WHERE status=?"
                params = (status,)
            sql += " ORDER BY business_date DESC,daily_token DESC"
            orders = [dict(row) for row in connection.execute(sql, params)]
            for order in orders:
                order['items'] = [dict(row) for row in connection.execute(
                    "SELECT product_name_snapshot,quantity FROM order_items WHERE order_id=? ORDER BY order_item_id",
                    (order['order_id'],),
                )]
                order['payments'] = [dict(row) for row in connection.execute(
                    "SELECT payment_id,amount_paise,method,payment_reference,recorded_at FROM payments "
                    "WHERE order_id=? AND status='Successful' ORDER BY recorded_at,payment_id",
                    (order['order_id'],),
                )]
                order['collected_paise'] = sum(row['amount_paise'] for row in order['payments'])
                order['outstanding_paise'] = max(0, order['grand_total_paise'] - order['collected_paise'])
            return orders
        finally:
            connection.close()

    def transition_status(self, order_id, new_status, reason, timestamp):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                order = connection.execute("SELECT status FROM orders WHERE order_id=?", (order_id,)).fetchone()
                if order is None:
                    raise ValueError('Order was not found.')
                previous = order['status']
                if new_status not in STATUS_TRANSITIONS.get(previous, set()):
                    raise ValueError(f'Cannot change an order from {previous} to {new_status}.')
                if new_status == 'Cancelled':
                    collected = connection.execute(
                        "SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=? AND status='Successful'",
                        (order_id,),
                    ).fetchone()[0]
                    if collected:
                        raise ValueError('Orders with collected payments cannot be cancelled here.')
                    sales = connection.execute(
                        "SELECT * FROM stock_movements WHERE reference_type='order' AND reference_id=? "
                        "AND movement_type='Sale' AND direction='OUT' ORDER BY movement_id", (order_id,),
                    ).fetchall()
                    for sale in sales:
                        _insert_movement(
                            connection, ingredient_id=sale['ingredient_id'],
                            ingredient_name=sale['ingredient_name_snapshot'], movement_type='Reversal',
                            direction='IN', quantity_micro=sale['quantity_micro'],
                            reference_type='movement', reference_id=sale['movement_id'],
                            reference=f"MOV-{sale['movement_id']}",
                            reason=f"Order cancellation: {reason}",
                            reversal_of_movement_id=sale['movement_id'],
                        )
                connection.execute("UPDATE orders SET status=? WHERE order_id=?", (new_status, order_id))
                connection.execute(
                    "INSERT INTO order_status_history(order_id,previous_status,new_status,changed_at,reason) "
                    "VALUES (?,?,?,?,?)", (order_id, previous, new_status, timestamp, reason),
                )
        finally:
            connection.close()

    def collect_payment(self, order_id, amount_paise, idempotency_key, timestamp):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                order = connection.execute(
                    "SELECT grand_total_paise,payment_choice,payment_status,status FROM orders WHERE order_id=?",
                    (order_id,),
                ).fetchone()
                if order is None:
                    raise ValueError('Order was not found.')
                existing = connection.execute(
                    "SELECT amount_paise,method FROM payments WHERE order_id=? AND idempotency_key=?",
                    (order_id, idempotency_key),
                ).fetchone()
                if existing is not None:
                    if existing['amount_paise'] != amount_paise or existing['method'] != 'Cash':
                        raise ValueError('This payment request key was already used with different details.')
                    collected = int(connection.execute(
                        "SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=? AND status='Successful'",
                        (order_id,),
                    ).fetchone()[0])
                    return {
                        'order_id': order_id, 'payment_status': order['payment_status'],
                        'collected_paise': collected,
                        'outstanding_paise': max(0, int(order['grand_total_paise']) - collected),
                        'duplicate': True,
                    }
                if order['payment_choice'] != 'At pickup':
                    raise ValueError('Only pay-at-pickup orders can be settled here.')
                if order['status'] == 'Cancelled':
                    raise ValueError('Cancelled orders cannot receive payment.')
                collected = int(connection.execute(
                    "SELECT COALESCE(SUM(amount_paise),0) FROM payments WHERE order_id=? AND status='Successful'",
                    (order_id,),
                ).fetchone()[0])
                outstanding = int(order['grand_total_paise']) - collected
                if amount_paise > outstanding:
                    raise ValueError('Payment exceeds the outstanding balance.')
                if amount_paise <= 0:
                    raise ValueError('Payment amount must be greater than zero.')
                connection.execute(
                    "INSERT INTO payments(order_id,amount_paise,method,status,recorded_at,payment_reference,idempotency_key) "
                    "VALUES (?,?,'Cash','Successful',?,'',?)",
                    (order_id, amount_paise, timestamp, idempotency_key),
                )
                updated = connection.execute("SELECT payment_status FROM orders WHERE order_id=?", (order_id,)).fetchone()
                new_collected = collected + amount_paise
                return {
                    'order_id': order_id, 'payment_status': updated['payment_status'],
                    'collected_paise': new_collected,
                    'outstanding_paise': int(order['grand_total_paise']) - new_collected,
                    'duplicate': False,
                }
        finally:
            connection.close()

    def payment_history(self, order_id):
        connection = connect(self.database_path)
        try:
            if connection.execute("SELECT 1 FROM orders WHERE order_id=?", (order_id,)).fetchone() is None:
                raise ValueError('Order was not found.')
            return [dict(row) for row in connection.execute(
                "SELECT payment_id,amount_paise,method,payment_reference,recorded_at FROM payments "
                "WHERE order_id=? AND status='Successful' ORDER BY recorded_at,payment_id", (order_id,),
            )]
        finally:
            connection.close()

    def status_history(self, order_id):
        connection = connect(self.database_path)
        try:
            return [dict(row) for row in connection.execute(
                "SELECT previous_status,new_status,changed_at,reason FROM order_status_history "
                "WHERE order_id=? ORDER BY history_id", (order_id,),
            )]
        finally:
            connection.close()

    def place(self, cart, payment_choice, timezone_name, idempotency_key):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                existing = connection.execute(
                    "SELECT * FROM orders WHERE idempotency_key=?", (idempotency_key,),
                ).fetchone()
                if existing is not None:
                    existing_items = [dict(row) for row in connection.execute(
                        "SELECT product_id,product_name_snapshot,quantity FROM order_items WHERE order_id=? ORDER BY order_item_id",
                        (existing['order_id'],),
                    ).fetchall()]
                    expected = sorted((int(item['product_id']), int(item['quantity'])) for item in existing_items)
                    submitted = sorted((int(product_id), int(quantity)) for product_id, quantity in cart.items())
                    if existing['payment_choice'] != payment_choice or expected != submitted:
                        raise ValueError('This order request key was already used with different order details.')
                    return {
                        'order_id': existing['order_id'], 'business_date': existing['business_date'],
                        'daily_token': existing['daily_token'], 'total_paise': existing['grand_total_paise'],
                        'status': existing['status'], 'payment_status': existing['payment_status'],
                        'items': [{'name': item['product_name_snapshot'], 'quantity': item['quantity']} for item in existing_items],
                        'duplicate': True,
                    }
                now = datetime.now(ZoneInfo(timezone_name))
                timestamp, business_date = now.isoformat(timespec='seconds'), now.date().isoformat()
                validated, consumption, subtotal = [], {}, 0
                for product_id, quantity in cart.items():
                    product = connection.execute("SELECT p.*,c.status category_status FROM products p JOIN categories c ON c.category_id=p.category_id WHERE p.product_id=?", (product_id,)).fetchone()
                    if product is None or product['availability_status'] != 'Available' or product['category_status'] != 'Active':
                        raise ValueError('A selected product is no longer available.')
                    recipe = connection.execute("SELECT r.recipe_id FROM recipes r WHERE r.product_id=?", (product_id,)).fetchone()
                    if recipe is None:
                        raise ValueError(f"{product['product_name']} has no valid recipe.")
                    lines = connection.execute("SELECT ri.ingredient_id,ri.quantity_micro,ri.unit,i.ingredient_name,i.status FROM recipe_ingredients ri JOIN ingredients i ON i.ingredient_id=ri.ingredient_id WHERE ri.recipe_id=?", (recipe['recipe_id'],)).fetchall()
                    if not lines or any(line['status'] != 'Active' for line in lines):
                        raise ValueError(f"{product['product_name']} has no valid recipe.")
                    for line in lines:
                        amount = int(line['quantity_micro']) * quantity
                        item = consumption.setdefault(line['ingredient_id'], {'amount':0,'line':line})
                        item['amount'] += amount
                    unit_price = int(product['selling_price_paise'])
                    total = unit_price * quantity
                    subtotal += total
                    validated.append((product, quantity, unit_price, total, lines))
                if not validated:
                    raise ValueError('Add at least one juice to the cart.')
                for ingredient_id, item in consumption.items():
                    if _stock_balance(connection, ingredient_id) < item['amount']:
                        raise ValueError(f"Insufficient stock for {item['line']['ingredient_name']}; the order was not placed.")
                token = int(connection.execute("SELECT COALESCE(MAX(daily_token),0)+1 FROM orders WHERE business_date=?", (business_date,)).fetchone()[0])
                paid = payment_choice == 'Immediate'
                cursor = connection.execute("INSERT INTO orders(business_date,daily_token,order_timestamp,subtotal_paise,grand_total_paise,status,payment_choice,payment_status,created_at,idempotency_key) VALUES (?,?,?,?,?,'Preparing',?,'Pending',?,?)", (business_date,token,timestamp,subtotal,subtotal,payment_choice,timestamp,idempotency_key))
                order_id = cursor.lastrowid
                connection.execute("INSERT INTO order_status_history(order_id,previous_status,new_status,changed_at) VALUES (?,NULL,'Preparing',?)", (order_id,timestamp))
                for product, quantity, unit_price, total, lines in validated:
                    item_id = connection.execute("INSERT INTO order_items(order_id,product_id,product_name_snapshot,quantity,unit_price_paise,line_total_paise) VALUES (?,?,?,?,?,?)", (order_id,product['product_id'],product['product_name'],quantity,unit_price,total)).lastrowid
                    for line in lines:
                        amount = int(line['quantity_micro']) * quantity
                        connection.execute("INSERT INTO order_ingredient_consumption(order_id,order_item_id,ingredient_id,ingredient_name_snapshot,consumed_quantity_micro,unit_snapshot) VALUES (?,?,?,?,?,?)", (order_id,item_id,line['ingredient_id'],line['ingredient_name'],amount,line['unit']))
                for ingredient_id, item in consumption.items():
                    _insert_movement(connection,ingredient_id=ingredient_id,ingredient_name=item['line']['ingredient_name'],movement_type='Sale',direction='OUT',quantity_micro=item['amount'],reference_type='order',reference_id=order_id,reference=f"ORD-{order_id}",reason=f"POS sale, token {token}")
                if paid:
                    connection.execute("INSERT INTO payments(order_id,amount_paise,method,status,recorded_at,idempotency_key) VALUES (?,?,'Cash','Successful',?,?)", (order_id,subtotal,timestamp,f"immediate-order:{order_id}"))
                return {'order_id':order_id,'business_date':business_date,'daily_token':token,'total_paise':subtotal,'status':'Preparing','payment_status':'Paid' if paid else 'Pending','items':[{'name':p['product_name'],'quantity':q} for p,q,*_ in validated],'duplicate':False}
        finally:
            connection.close()
