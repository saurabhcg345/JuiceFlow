import sqlite3

import pytest

from juiceflow.database.catalog_repositories import CategoryRepository, ProductRepository, SupplierRepository
from juiceflow.database.connection import connect
from juiceflow.services.categories import CategoryService
from juiceflow.services.products import ProductService
from juiceflow.services.suppliers import SupplierService
from juiceflow.utils.errors import ConflictError, ValidationError


def services(database_path):
    category_repository = CategoryRepository(database_path)
    product_repository = ProductRepository(database_path)
    supplier_repository = SupplierRepository(database_path)
    return (
        CategoryService(category_repository),
        ProductService(product_repository, category_repository),
        SupplierService(supplier_repository),
    )


def test_category_crud_search_filter_and_status(database_path):
    categories, _, _ = services(database_path)
    category_id = categories.create_category("Fresh Pressed", "Cold pressed menu")
    assert categories.get_category(category_id)["category_name"] == "Fresh Pressed"
    assert len(categories.list_categories(search="pressed", status="Active")) == 1
    categories.update_category(category_id, "Fresh Juice", "Seasonal", "Inactive")
    assert categories.list_categories(status="Inactive")[0]["category_name"] == "Fresh Juice"
    categories.delete_category(category_id)
    assert categories.list_categories() == []


def test_category_required_and_duplicate_names_are_rejected(database_path):
    categories, _, _ = services(database_path)
    with pytest.raises(ValidationError):
        categories.create_category("   ")
    categories.create_category("Smoothies")
    with pytest.raises(ConflictError):
        categories.create_category("smoothies")
    assert len(categories.list_categories()) == 1


def test_category_deletion_is_blocked_when_products_are_assigned(database_path):
    categories, products, _ = services(database_path)
    category_id = categories.create_category("Juices")
    products.create_product("Orange Juice", category_id, "", 8500)
    with pytest.raises(ConflictError, match="1 product"):
        categories.delete_category(category_id)
    categories.update_category(category_id, "Juices", "", "Inactive")
    assert categories.get_category(category_id)["status"] == "Inactive"
    assert categories.get_category(category_id)["product_count"] == 1


def test_category_get_count_and_delete_empty_category(database_path):
    categories, _, _ = services(database_path)
    category_id = categories.create_category("Empty")
    assert categories.get_category(category_id)["product_count"] == 0
    categories.delete_category(category_id)
    assert categories.list_categories() == []


def test_product_crud_integer_paise_search_filter_and_availability(database_path):
    categories, products, _ = services(database_path)
    juice_id = categories.create_category("Juices")
    smoothie_id = categories.create_category("Smoothies")
    product_id = products.create_product("Mango Magic", juice_id, "Mango and lime", 1299)
    product = products.get_product(product_id)
    assert product["selling_price_paise"] == 1299
    assert isinstance(product["selling_price_paise"], int)
    connection = connect(database_path)
    try:
        value_type = connection.execute(
            "SELECT typeof(selling_price_paise) FROM products WHERE product_id=?", (product_id,)
        ).fetchone()[0]
    finally:
        connection.close()
    assert value_type == "integer"
    assert len(products.list_products(search="lime", category_id=juice_id, availability_status="Available")) == 1
    assert products.list_products(category_id=smoothie_id) == []
    products.update_product(product_id, "Mango Cooler", smoothie_id, "", 1550, "Unavailable")
    updated = products.get_product(product_id)
    assert updated["product_name"] == "Mango Cooler"
    assert updated["category_id"] == smoothie_id
    assert updated["availability_status"] == "Unavailable"
    assert products.list_products(search="mango", category_id=smoothie_id, availability_status="Unavailable")
    assert products.delete_product(product_id) is True
    assert products.list_products() == []


@pytest.mark.parametrize("price", [0, -1, 1.25, "100"])
def test_product_rejects_invalid_price(database_path, price):
    categories, products, _ = services(database_path)
    category_id = categories.create_category("Juices")
    with pytest.raises(ValidationError):
        products.create_product("Orange Juice", category_id, "", price)
    assert products.list_products() == []


def test_product_service_enforces_maximum_price(database_path):
    categories, products, _ = services(database_path)
    category_id = categories.create_category("Juices")
    product_id = products.create_product("Maximum", category_id, "", 1_000_000_000)
    assert products.get_product(product_id)["selling_price_paise"] == 1_000_000_000
    with pytest.raises(ValidationError, match="10,000,000"):
        products.create_product("Too expensive", category_id, "", 1_000_000_001)


def test_inactive_category_cannot_be_assigned_to_new_or_moved_product(database_path):
    categories, products, _ = services(database_path)
    active = categories.create_category("Active")
    inactive = categories.create_category("Inactive", status="Inactive")
    with pytest.raises(ValidationError, match="active category"):
        products.create_product("New", inactive, "", 100)
    product_id = products.create_product("Existing", active, "", 100)
    with pytest.raises(ValidationError, match="active category"):
        products.update_product(product_id, "Existing", inactive, "", 100)
    categories.update_category(active, "Active", status="Inactive")
    # Existing assignment remains valid for edits that do not change category.
    products.update_product(product_id, "Existing updated", active, "", 100)
    assert products.get_product(product_id)["category_id"] == active


def test_category_deactivation_between_validation_and_product_insert_is_rejected(database_path):
    category_repository = CategoryRepository(database_path)
    category_id = category_repository.create("Juices", "", "Active")

    class DeactivatingCategoryRepository(CategoryRepository):
        def get(self, requested_id):
            category = super().get(requested_id)
            if requested_id == category_id and category["status"] == "Active":
                super().update(requested_id, category["category_name"], category["description"], "Inactive")
            return category

    products = ProductService(ProductRepository(database_path), DeactivatingCategoryRepository(database_path))
    with pytest.raises(ValidationError, match="active category"):
        products.create_product("Orange", category_id, "", 100)
    assert products.list_products() == []


def test_category_deactivation_between_validation_and_product_update_is_rejected(database_path):
    category_repository = CategoryRepository(database_path)
    source_id = category_repository.create("Source", "", "Active")
    target_id = category_repository.create("Target", "", "Active")
    product_repository = ProductRepository(database_path)
    product_id = ProductService(product_repository, category_repository).create_product("Orange", source_id, "", 100)

    class DeactivatingCategoryRepository(CategoryRepository):
        def get(self, requested_id):
            category = super().get(requested_id)
            if requested_id == target_id and category["status"] == "Active":
                super().update(requested_id, category["category_name"], category["description"], "Inactive")
            return category

    products = ProductService(product_repository, DeactivatingCategoryRepository(database_path))
    with pytest.raises(ValidationError, match="active category"):
        products.update_product(product_id, "Orange", target_id, "", 100)
    assert products.get_product(product_id)["category_id"] == source_id


def test_product_delete_unknown_id_is_not_found(database_path):
    _, products, _ = services(database_path)
    from juiceflow.utils.errors import NotFoundError
    with pytest.raises(NotFoundError):
        products.delete_product(999)


def test_product_delete_fallback_update_failure_rolls_back(database_path):
    categories, products, _ = services(database_path)
    category_id = categories.create_category("Juices")
    product_id = products.create_product("Apple", category_id, "", 500)
    connection = connect(database_path)
    try:
        connection.execute("CREATE TABLE product_refs(product_id INTEGER REFERENCES products(product_id) ON DELETE RESTRICT)")
        connection.execute("INSERT INTO product_refs VALUES (?)", (product_id,))
        connection.execute("CREATE TRIGGER reject_unavailable BEFORE UPDATE ON products BEGIN SELECT RAISE(ABORT, 'blocked'); END")
    finally:
        connection.close()
    with pytest.raises(sqlite3.IntegrityError):
        products.delete_product(product_id)
    assert products.get_product(product_id)["availability_status"] == "Available"


def test_product_delete_unrelated_integrity_error_is_not_retention(database_path):
    categories, products, _ = services(database_path)
    category_id = categories.create_category("Juices")
    product_id = products.create_product("Apple", category_id, "", 500)
    connection = connect(database_path)
    try:
        connection.execute("CREATE TRIGGER reject_product_delete BEFORE DELETE ON products BEGIN SELECT RAISE(ABORT, 'blocked'); END")
    finally:
        connection.close()
    with pytest.raises(sqlite3.IntegrityError):
        products.delete_product(product_id)
    assert products.get_product(product_id)["availability_status"] == "Available"


def test_product_delete_cascade_is_not_mistaken_for_restriction(database_path):
    categories, products, _ = services(database_path)
    category_id = categories.create_category("Juices")
    product_id = products.create_product("Apple", category_id, "", 500)
    connection = connect(database_path)
    try:
        connection.execute("CREATE TABLE cascade_refs(product_id INTEGER REFERENCES products(product_id) ON DELETE CASCADE)")
        connection.execute("INSERT INTO cascade_refs VALUES (?)", (product_id,))
    finally:
        connection.close()
    assert products.delete_product(product_id) is True
    connection = connect(database_path)
    try:
        assert connection.execute("SELECT COUNT(*) FROM cascade_refs").fetchone()[0] == 0
    finally:
        connection.close()


def test_product_required_fields_and_category_foreign_key(database_path):
    categories, products, _ = services(database_path)
    with pytest.raises(ValidationError):
        products.create_product(" ", 1, "", 100)
    with pytest.raises(ValidationError):
        products.create_product("No category", 456, "", 100)
    connection = connect(database_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO products(product_name,category_id,selling_price_paise) VALUES (?,?,?)",
                ("FK check", 456, 100),
            )
    finally:
        connection.close()


def test_referenced_product_is_retained_as_unavailable(database_path):
    categories, products, _ = services(database_path)
    category_id = categories.create_category("Juices")
    product_id = products.create_product("Apple Juice", category_id, "", 500)
    connection = connect(database_path)
    try:
        connection.execute(
            "CREATE TABLE future_order_lines(product_id INTEGER NOT NULL REFERENCES products(product_id) ON DELETE RESTRICT)"
        )
        connection.execute("INSERT INTO future_order_lines(product_id) VALUES (?)", (product_id,))
    finally:
        connection.close()
    assert products.delete_product(product_id) is False
    assert products.get_product(product_id)["availability_status"] == "Unavailable"


def test_category_create_update_failure_rolls_back(database_path):
    categories, _, _ = services(database_path)
    first = categories.create_category("Citrus")
    categories.create_category("Berry")
    with pytest.raises(ConflictError):
        categories.update_category(first, "Berry")
    assert categories.get_category(first)["category_name"] == "Citrus"


def test_supplier_crud_search_validation_and_status(database_path):
    _, _, suppliers = services(database_path)
    supplier_id = suppliers.create_supplier(
        "Orchard Co", "Asha Rao", "+91 98765-43210", "ASHA@EXAMPLE.COM", "Market Road", "Seasonal fruit"
    )
    supplier = suppliers.get_supplier(supplier_id)
    assert supplier["email"] == "asha@example.com"
    assert suppliers.list_suppliers(search="98765")
    assert suppliers.list_suppliers(search="asha")
    assert suppliers.list_suppliers(search="example.com")
    suppliers.update_supplier(supplier_id, "Orchard Collective", "Asha Rao", "", "", "", "", "Inactive")
    assert suppliers.list_suppliers(status="Inactive")[0]["supplier_name"] == "Orchard Collective"
    assert suppliers.list_suppliers(search="collective")
    assert suppliers.delete_supplier(supplier_id) is True
    assert suppliers.list_suppliers() == []


def test_supplier_required_fields_and_optional_phone_email_validation(database_path):
    _, _, suppliers = services(database_path)
    with pytest.raises(ValidationError):
        suppliers.create_supplier(" ")
    with pytest.raises(ValidationError, match="phone"):
        suppliers.create_supplier("Valid Name", phone_number="123")
    with pytest.raises(ValidationError, match="email"):
        suppliers.create_supplier("Valid Name", email="not-an-email")
    assert suppliers.list_suppliers() == []


@pytest.mark.parametrize("email", [".a@example.com", "a.@example.com", "a..b@example.com"])
def test_supplier_rejects_malformed_email_local_part(database_path, email):
    _, _, suppliers = services(database_path)
    with pytest.raises(ValidationError, match="email"):
        suppliers.create_supplier("Valid Name", email=email)


@pytest.mark.parametrize("phone", ["123456", "+1 (415) 555-2671", "+91 98765-43210"])
def test_supplier_phone_validation_edges(database_path, phone):
    _, _, suppliers = services(database_path)
    if phone == "123456":
        with pytest.raises(ValidationError, match="phone"):
            suppliers.create_supplier("Valid Name", phone_number=phone)
    else:
        suppliers.create_supplier("Valid Name", phone_number=phone)


def test_supplier_delete_unknown_id_is_not_found(database_path):
    _, _, suppliers = services(database_path)
    from juiceflow.utils.errors import NotFoundError
    with pytest.raises(NotFoundError):
        suppliers.delete_supplier(999)


def test_supplier_delete_fallback_update_failure_rolls_back(database_path):
    _, _, suppliers = services(database_path)
    supplier_id = suppliers.create_supplier("Fruit Co")
    connection = connect(database_path)
    try:
        connection.execute("CREATE TABLE supplier_refs(supplier_id INTEGER REFERENCES suppliers(supplier_id) ON DELETE RESTRICT)")
        connection.execute("INSERT INTO supplier_refs VALUES (?)", (supplier_id,))
        connection.execute("CREATE TRIGGER reject_inactive BEFORE UPDATE ON suppliers BEGIN SELECT RAISE(ABORT, 'blocked'); END")
    finally:
        connection.close()
    with pytest.raises(sqlite3.IntegrityError):
        suppliers.delete_supplier(supplier_id)
    assert suppliers.get_supplier(supplier_id)["status"] == "Active"


def test_supplier_delete_unrelated_integrity_error_is_not_retention(database_path):
    _, _, suppliers = services(database_path)
    supplier_id = suppliers.create_supplier("Fruit Co")
    connection = connect(database_path)
    try:
        connection.execute("CREATE TRIGGER reject_supplier_delete BEFORE DELETE ON suppliers BEGIN SELECT RAISE(ABORT, 'blocked'); END")
    finally:
        connection.close()
    with pytest.raises(sqlite3.IntegrityError):
        suppliers.delete_supplier(supplier_id)
    assert suppliers.get_supplier(supplier_id)["status"] == "Active"


def test_referenced_supplier_is_retained_as_inactive(database_path):
    _, _, suppliers = services(database_path)
    supplier_id = suppliers.create_supplier("Fruit Wholesale")
    connection = connect(database_path)
    try:
        connection.execute(
            "CREATE TABLE future_purchases(supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id) ON DELETE RESTRICT)"
        )
        connection.execute("INSERT INTO future_purchases(supplier_id) VALUES (?)", (supplier_id,))
    finally:
        connection.close()
    assert suppliers.delete_supplier(supplier_id) is False
    assert suppliers.get_supplier(supplier_id)["status"] == "Inactive"
