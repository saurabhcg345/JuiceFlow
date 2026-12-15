from datetime import timedelta

from juiceflow.database.catalog_repositories import CategoryRepository, ProductRepository
from juiceflow.database.connection import connect
from juiceflow.database.inventory_repositories import IngredientRepository, RecipeRepository
from juiceflow.database.order_repository import OrderRepository
from juiceflow.database.report_repository import ReportRepository
from juiceflow.services.categories import CategoryService
from juiceflow.services.ingredients import IngredientService
from juiceflow.services.orders import OrderService
from juiceflow.services.products import ProductService
from juiceflow.services.recipes import RecipeService
from juiceflow.services.reports import ReportsService


def _menu(path):
    categories = CategoryRepository(path)
    products = ProductRepository(path)
    ingredients = IngredientRepository(path)
    category_id = CategoryService(categories).create_category('Juices')
    apple = ProductService(products, categories).create_product('Apple Juice', category_id, '', 10000)
    berry = ProductService(products, categories).create_product('Berry Juice', category_id, '', 5000)
    ingredient_id = IngredientService(ingredients).create_ingredient('Fruit', base_unit='kg', opening_stock='5')
    recipes = RecipeService(RecipeRepository(path), ingredients, products)
    for product_id in (apple, berry):
        recipes.create_recipe(product_id, '', [{'ingredient_id': ingredient_id, 'quantity': '0.25', 'unit': 'kg'}])
    return apple, berry, ingredient_id


def test_sales_collections_date_ranges_and_inventory_sources(database_path):
    apple, berry, ingredient_id = _menu(database_path)
    reports = ReportsService(ReportRepository(database_path))
    orders = OrderService(OrderRepository(database_path))
    today = reports.business_today()

    immediate = orders.place_order({apple: 2}, 'Immediate', 'Asia/Kolkata', 'report-immediate')
    cancelled = orders.place_order({apple: 1}, 'At pickup', 'Asia/Kolkata', 'report-cancelled')
    orders.change_status(cancelled['order_id'], 'Cancelled', 'Cancelled for report test')
    partial_cash = orders.place_order({berry: 1}, 'At pickup', 'Asia/Kolkata', 'report-partial-cash')
    orders.collect_payment(partial_cash['order_id'], 1000, 'cash-report-partial')
    partial_legacy = orders.place_order({berry: 1}, 'At pickup', 'Asia/Kolkata', 'report-partial-legacy')
    unpaid = orders.place_order({berry: 1}, 'At pickup', 'Asia/Kolkata', 'report-unpaid')

    # Simulate a pre-cash-only historical record in the isolated database.
    connection = connect(database_path)
    try:
        connection.execute('DROP TRIGGER payments_cash_only')
        connection.execute(
            "INSERT INTO payments(order_id,amount_paise,method,status,recorded_at,payment_reference,idempotency_key) "
            "VALUES (?,500,'UPI','Successful',?,'legacy-ref','legacy-report-payment')",
            (partial_legacy['order_id'], f"{today.isoformat()}T10:00:00+05:30"),
        )
        connection.execute(
            "CREATE TRIGGER payments_cash_only BEFORE INSERT ON payments WHEN NEW.method != 'Cash' "
            "BEGIN SELECT RAISE(ABORT, 'only cash payments are supported'); END"
        )
    finally:
        connection.close()

    start_of_month = today.replace(day=1)
    sales = reports.sales_report(start_of_month, today)
    assert sales['sales_paise'] == 35000
    assert sales['order_count'] == 4
    assert sales['average_order_value_paise'] == 8750
    product_sales = {row['product_name']: row for row in sales['products']}
    assert (product_sales['Apple Juice']['quantity'], product_sales['Apple Juice']['revenue_paise']) == (2, 20000)
    assert (product_sales['Berry Juice']['quantity'], product_sales['Berry Juice']['revenue_paise']) == (3, 15000)
    assert reports.sales_report(today, today)['sales_paise'] == 35000
    assert reports.sales_report(today - timedelta(days=1), today - timedelta(days=1))['sales_paise'] == 0

    collections = reports.collections_report(start_of_month, today)
    assert collections['cash_paise'] == 21000
    assert collections['cash_payment_count'] == 2
    assert collections['non_cash_paise'] == 500
    assert collections['non_cash_payment_count'] == 1
    assert collections['total_paise'] == 21500
    assert collections['outstanding_paise'] == 13500
    assert collections['partially_paid_count'] == 2
    assert collections['unpaid_count'] == 1
    assert reports.collections_report(today, today)['total_paise'] == 21500
    assert reports.collections_report(today - timedelta(days=1), today - timedelta(days=1))['total_paise'] == 0

    dashboard = reports.dashboard()
    assert dashboard['sales_paise'] == 35000
    assert dashboard['cash_collected_paise'] == 21000
    assert dashboard['outstanding_paise'] == 13500
    assert dashboard['orders_today'] == 5
    assert dashboard['preparing'] == 4
    assert dashboard['recent_orders']

    inventory = reports.inventory_summary()
    ingredient = next(row for row in inventory['ingredients'] if row['ingredient_id'] == ingredient_id)
    assert ingredient['stock_micro'] == IngredientRepository(database_path).get(ingredient_id)['stock_micro']
    # The cancelled order's stock movement is reversed; five accepted portions remain deducted.
    assert ingredient['stock_micro'] == 3_750_000_000
    assert inventory['movements']
