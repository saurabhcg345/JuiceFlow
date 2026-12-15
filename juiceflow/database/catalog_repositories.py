"""Parameterized repositories for categories, products, and suppliers."""

from juiceflow.database.connection import connect, get_database_path, transaction


def _has_referencing_rows(connection, parent_table, parent_id):
    """Confirm an actual child-row reference after a delete integrity failure."""
    parent_id_column = {"products": "product_id", "suppliers": "supplier_id"}[parent_table]
    tables = connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    for row in tables:
        child_table = row[0]
        quoted_child = '"' + child_table.replace('"', '""') + '"'
        for foreign_key in connection.execute(f"PRAGMA foreign_key_list({quoted_child})").fetchall():
            referenced_table, child_column, parent_column = foreign_key[2], foreign_key[3], foreign_key[4]
            on_delete = foreign_key[6].upper()
            if (
                referenced_table != parent_table
                or parent_column not in (None, parent_id_column)
                or on_delete not in ("RESTRICT", "NO ACTION")
            ):
                continue
            quoted_column = '"' + child_column.replace('"', '""') + '"'
            if connection.execute(
                f"SELECT 1 FROM {quoted_child} WHERE {quoted_column}=? LIMIT 1", (parent_id,)
            ).fetchone():
                return True
    return False


class CategoryRepository:
    def __init__(self, database_path=None):
        self.database_path = database_path or get_database_path()

    def list_all(self):
        connection = connect(self.database_path)
        try:
            return [dict(row) for row in connection.execute(
                "SELECT c.*, COUNT(p.product_id) AS product_count FROM categories c "
                "LEFT JOIN products p ON p.category_id=c.category_id "
                "GROUP BY c.category_id ORDER BY c.category_name COLLATE NOCASE"
            ).fetchall()]
        finally:
            connection.close()

    def get(self, category_id):
        connection = connect(self.database_path)
        try:
            row = connection.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM products p WHERE p.category_id=c.category_id) AS product_count "
                "FROM categories c WHERE c.category_id=?", (category_id,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            connection.close()

    def create(self, name, description, status):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                cursor = connection.execute(
                    "INSERT INTO categories(category_name,description,status) VALUES (?,?,?)",
                    (name, description, status),
                )
                return cursor.lastrowid
        finally:
            connection.close()

    def update(self, category_id, name, description, status):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                cursor = connection.execute(
                    "UPDATE categories SET category_name=?,description=?,status=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE category_id=?",
                    (name, description, status, category_id),
                )
                return cursor.rowcount > 0
        finally:
            connection.close()

    def delete(self, category_id):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                count = connection.execute("SELECT COUNT(*) FROM products WHERE category_id=?", (category_id,)).fetchone()[0]
                if count:
                    return count
                cursor = connection.execute("DELETE FROM categories WHERE category_id=?", (category_id,))
                return 0 if cursor.rowcount else None
        finally:
            connection.close()


class ProductRepository:
    def __init__(self, database_path=None):
        self.database_path = database_path or get_database_path()

    def list_all(self):
        connection = connect(self.database_path)
        try:
            return [dict(row) for row in connection.execute(
                "SELECT p.*, c.category_name, c.status AS category_status FROM products p "
                "JOIN categories c ON c.category_id=p.category_id ORDER BY p.product_name COLLATE NOCASE"
            ).fetchall()]
        finally:
            connection.close()

    def get(self, product_id):
        connection = connect(self.database_path)
        try:
            row = connection.execute(
                "SELECT p.*, c.category_name, c.status AS category_status FROM products p "
                "JOIN categories c ON c.category_id=p.category_id WHERE p.product_id=?", (product_id,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            connection.close()

    def create(self, name, category_id, description, price_paise, status):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                category = connection.execute(
                    "SELECT status FROM categories WHERE category_id=?", (category_id,)
                ).fetchone()
                if category is None or category["status"] != "Active":
                    return None
                cursor = connection.execute(
                    "INSERT INTO products(product_name,category_id,description,selling_price_paise,availability_status) VALUES (?,?,?,?,?)",
                    (name, category_id, description, price_paise, status),
                )
                return cursor.lastrowid
        finally:
            connection.close()

    def update(self, product_id, name, category_id, description, price_paise, status):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                existing = connection.execute(
                    "SELECT category_id FROM products WHERE product_id=?", (product_id,)
                ).fetchone()
                if existing is None:
                    return False
                category = connection.execute(
                    "SELECT status FROM categories WHERE category_id=?", (category_id,)
                ).fetchone()
                if category is None:
                    return None
                if category["status"] != "Active" and category_id != existing["category_id"]:
                    return None
                cursor = connection.execute(
                    "UPDATE products SET product_name=?,category_id=?,description=?,selling_price_paise=?,availability_status=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE product_id=?",
                    (name, category_id, description, price_paise, status, product_id),
                )
                return cursor.rowcount > 0
        finally:
            connection.close()

    def delete(self, product_id):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                exists = connection.execute("SELECT 1 FROM products WHERE product_id=?", (product_id,)).fetchone()
                if not exists:
                    return None
                if _has_referencing_rows(connection, "products", product_id):
                    connection.execute(
                        "UPDATE products SET availability_status='Unavailable',updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE product_id=?",
                        (product_id,),
                    )
                    return False
                cursor = connection.execute("DELETE FROM products WHERE product_id=?", (product_id,))
                return True if cursor.rowcount else None
        finally:
            connection.close()


class SupplierRepository:
    def __init__(self, database_path=None):
        self.database_path = database_path or get_database_path()

    def list_all(self):
        connection = connect(self.database_path)
        try:
            return [dict(row) for row in connection.execute(
                "SELECT * FROM suppliers ORDER BY supplier_name COLLATE NOCASE"
            ).fetchall()]
        finally:
            connection.close()

    def get(self, supplier_id):
        connection = connect(self.database_path)
        try:
            row = connection.execute("SELECT * FROM suppliers WHERE supplier_id=?", (supplier_id,)).fetchone()
            return dict(row) if row else None
        finally:
            connection.close()

    def create(self, values):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                cursor = connection.execute(
                    "INSERT INTO suppliers(supplier_name,contact_person,phone_number,email,address,notes,status) "
                    "VALUES (?,?,?,?,?,?,?)", values,
                )
                return cursor.lastrowid
        finally:
            connection.close()

    def update(self, supplier_id, values):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                cursor = connection.execute(
                    "UPDATE suppliers SET supplier_name=?,contact_person=?,phone_number=?,email=?,address=?,notes=?,status=?,"
                    "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE supplier_id=?",
                    (*values, supplier_id),
                )
                return cursor.rowcount > 0
        finally:
            connection.close()

    def delete(self, supplier_id):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                exists = connection.execute("SELECT 1 FROM suppliers WHERE supplier_id=?", (supplier_id,)).fetchone()
                if not exists:
                    return None
                if _has_referencing_rows(connection, "suppliers", supplier_id):
                    connection.execute(
                        "UPDATE suppliers SET status='Inactive',updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE supplier_id=?",
                        (supplier_id,),
                    )
                    return False
                cursor = connection.execute("DELETE FROM suppliers WHERE supplier_id=?", (supplier_id,))
                return True if cursor.rowcount else None
        finally:
            connection.close()
