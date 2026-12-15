"""Create the Phase 2 category, product, and supplier tables."""

VERSION = 2
NAME = "catalog_and_suppliers"


def up(connection):
    connection.execute(
        "CREATE TABLE categories ("
        "category_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "category_name TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK(length(trim(category_name)) BETWEEN 1 AND 80), "
        "description TEXT NOT NULL DEFAULT '' CHECK(length(description) <= 500), "
        "status TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Inactive')), "
        "created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), "
        "updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
        ")"
    )
    connection.execute(
        "CREATE TABLE products ("
        "product_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "product_name TEXT NOT NULL CHECK(length(trim(product_name)) BETWEEN 1 AND 120), "
        "category_id INTEGER NOT NULL REFERENCES categories(category_id) ON UPDATE RESTRICT ON DELETE RESTRICT, "
        "description TEXT NOT NULL DEFAULT '' CHECK(length(description) <= 1000), "
        "selling_price_paise INTEGER NOT NULL CHECK(typeof(selling_price_paise)='integer' AND selling_price_paise > 0), "
        "availability_status TEXT NOT NULL DEFAULT 'Available' CHECK(availability_status IN ('Available','Unavailable')), "
        "created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), "
        "updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
        ")"
    )
    connection.execute(
        "CREATE TABLE suppliers ("
        "supplier_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "supplier_name TEXT NOT NULL CHECK(length(trim(supplier_name)) BETWEEN 1 AND 120), "
        "contact_person TEXT NOT NULL DEFAULT '' CHECK(length(contact_person) <= 120), "
        "phone_number TEXT NOT NULL DEFAULT '' CHECK(length(phone_number) <= 30), "
        "email TEXT NOT NULL DEFAULT '' CHECK(length(email) <= 254), "
        "address TEXT NOT NULL DEFAULT '' CHECK(length(address) <= 1000), "
        "notes TEXT NOT NULL DEFAULT '' CHECK(length(notes) <= 2000), "
        "status TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Inactive')), "
        "created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), "
        "updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
        ")"
    )
    connection.execute("CREATE INDEX idx_products_category_status ON products(category_id, availability_status)")
    connection.execute("CREATE INDEX idx_products_name ON products(product_name COLLATE NOCASE)")
    connection.execute("CREATE INDEX idx_categories_status_name ON categories(status, category_name COLLATE NOCASE)")
    connection.execute("CREATE INDEX idx_suppliers_status_name ON suppliers(status, supplier_name COLLATE NOCASE)")
    connection.execute("CREATE INDEX idx_suppliers_phone ON suppliers(phone_number)")
    connection.execute("CREATE INDEX idx_suppliers_contact ON suppliers(contact_person COLLATE NOCASE)")
