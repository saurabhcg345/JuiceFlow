"""Transactional repositories for ingredients, recipes, and stock ledger records."""

from juiceflow.database.connection import connect, get_database_path, transaction
from juiceflow.utils.errors import ConflictError, NotFoundError, ValidationError
from juiceflow.utils.quantities import MAX_QUANTITY_MICRO, unit_dimension


def _stock_balance(connection, ingredient_id):
    row = connection.execute(
        "SELECT COALESCE(SUM(CASE direction WHEN 'IN' THEN quantity_micro ELSE -quantity_micro END),0) "
        "FROM stock_movements WHERE ingredient_id=?", (ingredient_id,)
    ).fetchone()
    return int(row[0])


def _insert_movement(connection, *, ingredient_id, ingredient_name, movement_type, direction, quantity_micro,
                     reference_type="", reference_id=None, reference="", reason="", source_purchase_id=None,
                     reversal_of_movement_id=None):
    connection.execute(
        "INSERT INTO stock_movements(ingredient_id,ingredient_name_snapshot,movement_type,direction,quantity_micro,"
        "reference_type,reference_id,reference,reason,source_purchase_id,reversal_of_movement_id) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (ingredient_id, ingredient_name, movement_type, direction, quantity_micro, reference_type, reference_id,
         reference, reason, source_purchase_id, reversal_of_movement_id),
    )


class IngredientRepository:
    def __init__(self, database_path=None):
        self.database_path = database_path or get_database_path()

    def list_all(self):
        connection = connect(self.database_path)
        try:
            return [dict(row) for row in connection.execute(
                "SELECT i.*, COALESCE(SUM(CASE m.direction WHEN 'IN' THEN m.quantity_micro ELSE -m.quantity_micro END),0) "
                "AS stock_micro FROM ingredients i LEFT JOIN stock_movements m ON m.ingredient_id=i.ingredient_id "
                "GROUP BY i.ingredient_id ORDER BY i.ingredient_name COLLATE NOCASE"
            ).fetchall()]
        finally:
            connection.close()

    def get(self, ingredient_id):
        connection = connect(self.database_path)
        try:
            row = connection.execute(
                "SELECT i.*, COALESCE((SELECT SUM(CASE direction WHEN 'IN' THEN quantity_micro ELSE -quantity_micro END) "
                "FROM stock_movements m WHERE m.ingredient_id=i.ingredient_id),0) AS stock_micro "
                "FROM ingredients i WHERE ingredient_id=?", (ingredient_id,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            connection.close()

    def create(self, name, description, base_unit, opening_micro, minimum_micro, status):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                cursor = connection.execute(
                    "INSERT INTO ingredients(ingredient_name,description,base_unit,opening_micro,minimum_micro,status) "
                    "VALUES (?,?,?,?,?,?)", (name, description, base_unit, opening_micro, minimum_micro, status),
                )
                ingredient_id = cursor.lastrowid
                if opening_micro:
                    _insert_movement(
                        connection, ingredient_id=ingredient_id, ingredient_name=name,
                        movement_type="Opening", direction="IN", quantity_micro=opening_micro,
                        reference_type="ingredient", reference_id=ingredient_id, reference=f"ING-{ingredient_id}",
                        reason="Opening stock",
                    )
                return ingredient_id
        finally:
            connection.close()

    def update(self, ingredient_id, name, description, base_unit, minimum_micro, status):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                current = connection.execute(
                    "SELECT base_unit FROM ingredients WHERE ingredient_id=?", (ingredient_id,)
                ).fetchone()
                if current is None:
                    return False
                if base_unit != current["base_unit"]:
                    referenced = connection.execute(
                        "SELECT 1 FROM stock_movements WHERE ingredient_id=? UNION ALL "
                        "SELECT 1 FROM recipe_ingredients WHERE ingredient_id=? LIMIT 1",
                        (ingredient_id, ingredient_id),
                    ).fetchone()
                    if referenced:
                        raise ConflictError("The base unit cannot change after the ingredient is used in a recipe or stock movement")
                cursor = connection.execute(
                    "UPDATE ingredients SET ingredient_name=?,description=?,base_unit=?,minimum_micro=?,status=?,"
                    "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE ingredient_id=?",
                    (name, description, base_unit, minimum_micro, status, ingredient_id)
                )
                return cursor.rowcount > 0
        finally:
            connection.close()

    def delete(self, ingredient_id):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                current = connection.execute(
                    "SELECT ingredient_name FROM ingredients WHERE ingredient_id=?", (ingredient_id,)
                ).fetchone()
                if current is None:
                    return None
                referenced = connection.execute(
                    "SELECT 1 FROM stock_movements WHERE ingredient_id=? UNION ALL "
                    "SELECT 1 FROM recipe_ingredients WHERE ingredient_id=? UNION ALL "
                    "SELECT 1 FROM stock_purchase_lines WHERE ingredient_id=? LIMIT 1",
                    (ingredient_id, ingredient_id, ingredient_id),
                ).fetchone()
                if referenced:
                    connection.execute(
                        "UPDATE ingredients SET status='Inactive',updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE ingredient_id=?",
                        (ingredient_id,),
                    )
                    return False
                connection.execute("DELETE FROM ingredients WHERE ingredient_id=?", (ingredient_id,))
                return True
        finally:
            connection.close()

    def add_movement(self, ingredient_id, movement_type, direction, quantity_micro, *, reference="", reason=""):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                ingredient = connection.execute(
                    "SELECT ingredient_name,status FROM ingredients WHERE ingredient_id=?", (ingredient_id,)
                ).fetchone()
                if ingredient is None:
                    raise NotFoundError("Ingredient was not found")
                if ingredient["status"] != "Active":
                    raise ValidationError("Activate the ingredient before recording stock")
                current = _stock_balance(connection, ingredient_id)
                updated = current + (quantity_micro if direction == "IN" else -quantity_micro)
                if updated < 0:
                    raise ConflictError("Insufficient stock for this outgoing movement")
                if updated > MAX_QUANTITY_MICRO:
                    raise ValidationError("Stock exceeds the supported inventory limit")
                _insert_movement(
                    connection, ingredient_id=ingredient_id, ingredient_name=ingredient["ingredient_name"],
                    movement_type=movement_type, direction=direction, quantity_micro=quantity_micro,
                    reference_type="manual", reference=reference or f"Manual {movement_type.lower()}", reason=reason,
                )
                return connection.execute("SELECT last_insert_rowid()").fetchone()[0]
        finally:
            connection.close()

    def ensure_starter_stock_once(self, ingredient_id, seed_key, target_quantity_micro):
        """Top an ingredient up to its starter level once, preserving all prior ledger rows."""
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                seeded = connection.execute(
                    "SELECT 1 FROM starter_menu_stock_seeds WHERE seed_key=? OR ingredient_id=?",
                    (seed_key, ingredient_id),
                ).fetchone()
                if seeded:
                    return False
                ingredient = connection.execute(
                    "SELECT ingredient_name,status FROM ingredients WHERE ingredient_id=?", (ingredient_id,)
                ).fetchone()
                if ingredient is None or ingredient["status"] != "Active":
                    return False
                current = _stock_balance(connection, ingredient_id)
                shortage = max(0, target_quantity_micro - current)
                if shortage:
                    _insert_movement(
                        connection,
                        ingredient_id=ingredient_id,
                        ingredient_name=ingredient["ingredient_name"],
                        movement_type="Adjustment",
                        direction="IN",
                        quantity_micro=shortage,
                        reference_type="starter_menu",
                        reference=f"STARTER-MENU:{seed_key}",
                        reason="One-time starter menu stock top-up",
                    )
                connection.execute(
                    "INSERT INTO starter_menu_stock_seeds(seed_key,ingredient_id,target_quantity_micro) VALUES (?,?,?)",
                    (seed_key, ingredient_id, target_quantity_micro),
                )
                return bool(shortage)
        finally:
            connection.close()

    def reverse_movement(self, movement_id, reason):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                original = connection.execute(
                    "SELECT * FROM stock_movements WHERE movement_id=?", (movement_id,)
                ).fetchone()
                if original is None:
                    raise NotFoundError("Stock movement was not found")
                if original["movement_type"] == "Reversal":
                    raise ValidationError("A reversal movement cannot itself be reversed")
                if connection.execute(
                    "SELECT 1 FROM stock_movements WHERE reversal_of_movement_id=?", (movement_id,)
                ).fetchone():
                    raise ConflictError("This movement has already been reversed")
                direction = "OUT" if original["direction"] == "IN" else "IN"
                current = _stock_balance(connection, original["ingredient_id"])
                updated = current + (original["quantity_micro"] if direction == "IN" else -original["quantity_micro"])
                if updated < 0:
                    raise ConflictError("This movement cannot be reversed because the stock has since been used")
                if updated > MAX_QUANTITY_MICRO:
                    raise ValidationError("Reversal would exceed the supported stock limit")
                ingredient = connection.execute(
                    "SELECT ingredient_name FROM ingredients WHERE ingredient_id=?", (original["ingredient_id"],)
                ).fetchone()
                _insert_movement(
                    connection, ingredient_id=original["ingredient_id"],
                    ingredient_name=ingredient["ingredient_name"], movement_type="Reversal", direction=direction,
                    quantity_micro=original["quantity_micro"], reference_type="movement", reference_id=movement_id,
                    reference=f"MOV-{movement_id}", reason=reason, reversal_of_movement_id=movement_id,
                )
                return connection.execute("SELECT last_insert_rowid()").fetchone()[0]
        finally:
            connection.close()


class RecipeRepository:
    def __init__(self, database_path=None):
        self.database_path = database_path or get_database_path()

    def list_all(self):
        connection = connect(self.database_path)
        try:
            return [dict(row) for row in connection.execute(
                "SELECT r.*,p.product_name,COUNT(ri.recipe_ingredient_id) AS ingredient_count "
                "FROM recipes r JOIN products p ON p.product_id=r.product_id "
                "LEFT JOIN recipe_ingredients ri ON ri.recipe_id=r.recipe_id "
                "GROUP BY r.recipe_id ORDER BY p.product_name COLLATE NOCASE"
            ).fetchall()]
        finally:
            connection.close()

    def get(self, recipe_id):
        connection = connect(self.database_path)
        try:
            row = connection.execute(
                "SELECT r.*,p.product_name FROM recipes r JOIN products p ON p.product_id=r.product_id WHERE r.recipe_id=?",
                (recipe_id,),
            ).fetchone()
            if row is None:
                return None
            recipe = dict(row)
            recipe["ingredients"] = [dict(item) for item in connection.execute(
                "SELECT ri.*,i.ingredient_name,i.base_unit,i.status AS ingredient_status "
                "FROM recipe_ingredients ri JOIN ingredients i ON i.ingredient_id=ri.ingredient_id "
                "WHERE ri.recipe_id=? ORDER BY i.ingredient_name COLLATE NOCASE", (recipe_id,)
            ).fetchall()]
            return recipe
        finally:
            connection.close()

    @staticmethod
    def _check_active_ingredients(connection, lines):
        for line in lines:
            ingredient = connection.execute(
                "SELECT status,base_unit FROM ingredients WHERE ingredient_id=?", (line["ingredient_id"],)
            ).fetchone()
            if ingredient is None:
                raise ValidationError("Select an existing ingredient for every recipe line")
            if ingredient["status"] != "Active":
                raise ValidationError("Inactive ingredients cannot be added to or saved in a recipe")
            if unit_dimension(line["unit"]) != unit_dimension(ingredient["base_unit"]):
                raise ValidationError("Recipe unit is not compatible with the ingredient base unit")

    @staticmethod
    def _insert_lines(connection, recipe_id, lines):
        connection.executemany(
            "INSERT INTO recipe_ingredients(recipe_id,ingredient_id,quantity_micro,unit) VALUES (?,?,?,?)",
            [(recipe_id, line["ingredient_id"], line["quantity_micro"], line["unit"]) for line in lines],
        )

    def create(self, product_id, instructions, lines):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                if not connection.execute("SELECT 1 FROM products WHERE product_id=?", (product_id,)).fetchone():
                    raise NotFoundError("Product was not found")
                self._check_active_ingredients(connection, lines)
                cursor = connection.execute("INSERT INTO recipes(product_id,instructions) VALUES (?,?)", (product_id, instructions))
                self._insert_lines(connection, cursor.lastrowid, lines)
                return cursor.lastrowid
        finally:
            connection.close()

    def update(self, recipe_id, product_id, instructions, lines):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                if not connection.execute("SELECT 1 FROM recipes WHERE recipe_id=?", (recipe_id,)).fetchone():
                    raise NotFoundError("Recipe was not found")
                if not connection.execute("SELECT 1 FROM products WHERE product_id=?", (product_id,)).fetchone():
                    raise NotFoundError("Product was not found")
                self._check_active_ingredients(connection, lines)
                connection.execute(
                    "UPDATE recipes SET product_id=?,instructions=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE recipe_id=?",
                    (product_id, instructions, recipe_id),
                )
                connection.execute("DELETE FROM recipe_ingredients WHERE recipe_id=?", (recipe_id,))
                self._insert_lines(connection, recipe_id, lines)
        finally:
            connection.close()

    def delete(self, recipe_id):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                cursor = connection.execute("DELETE FROM recipes WHERE recipe_id=?", (recipe_id,))
                return cursor.rowcount > 0
        finally:
            connection.close()


class InventoryRepository:
    def __init__(self, database_path=None):
        self.database_path = database_path or get_database_path()

    def record_purchase(self, purchase_date, supplier_id, reference_number, notes, total_paise, lines):
        connection = connect(self.database_path)
        try:
            with transaction(connection, immediate=True):
                supplier = connection.execute(
                    "SELECT supplier_name,status FROM suppliers WHERE supplier_id=?", (supplier_id,)
                ).fetchone()
                if supplier is None:
                    raise NotFoundError("Supplier was not found")
                if supplier["status"] != "Active":
                    raise ValidationError("Choose an active supplier for a new purchase")
                ingredients = {}
                for line in lines:
                    ingredient = connection.execute(
                        "SELECT ingredient_name,base_unit,status FROM ingredients WHERE ingredient_id=?",
                        (line["ingredient_id"],),
                    ).fetchone()
                    if ingredient is None or ingredient["status"] != "Active":
                        raise ValidationError("Choose active ingredients for every purchase line")
                    if unit_dimension(line["unit"]) != unit_dimension(ingredient["base_unit"]):
                        raise ValidationError("Purchase unit is not compatible with the ingredient base unit")
                    ingredients[line["ingredient_id"]] = ingredient
                    if _stock_balance(connection, line["ingredient_id"]) + line["quantity_micro"] > MAX_QUANTITY_MICRO:
                        raise ValidationError("Purchase would exceed the supported stock limit")
                cursor = connection.execute(
                    "INSERT INTO stock_purchases(purchase_date,supplier_id,supplier_name_snapshot,reference_number,notes,total_paise) "
                    "VALUES (?,?,?,?,?,?)", (purchase_date, supplier_id, supplier["supplier_name"], reference_number, notes, total_paise)
                )
                purchase_id = cursor.lastrowid
                for line in lines:
                    ingredient = ingredients[line["ingredient_id"]]
                    connection.execute(
                        "INSERT INTO stock_purchase_lines(purchase_id,ingredient_id,ingredient_name_snapshot,quantity_micro,unit,unit_cost_paise,line_total_paise) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (purchase_id, line["ingredient_id"], ingredient["ingredient_name"], line["quantity_micro"],
                         line["unit"], line["unit_cost_paise"], line["line_total_paise"]),
                    )
                    _insert_movement(
                        connection, ingredient_id=line["ingredient_id"], ingredient_name=ingredient["ingredient_name"],
                        movement_type="Purchase", direction="IN", quantity_micro=line["quantity_micro"],
                        reference_type="purchase", reference_id=purchase_id, reference=f"PUR-{purchase_id}",
                        reason=notes or reference_number or "Stock purchase", source_purchase_id=purchase_id,
                    )
                return purchase_id
        finally:
            connection.close()

    def list_purchases(self):
        connection = connect(self.database_path)
        try:
            return [dict(row) for row in connection.execute(
                "SELECT p.*,COUNT(l.purchase_line_id) AS line_count FROM stock_purchases p "
                "LEFT JOIN stock_purchase_lines l ON l.purchase_id=p.purchase_id "
                "GROUP BY p.purchase_id ORDER BY p.purchase_date DESC,p.purchase_id DESC"
            ).fetchall()]
        finally:
            connection.close()

    def get_purchase(self, purchase_id):
        connection = connect(self.database_path)
        try:
            row = connection.execute("SELECT * FROM stock_purchases WHERE purchase_id=?", (purchase_id,)).fetchone()
            if row is None:
                return None
            purchase = dict(row)
            purchase["lines"] = [dict(line) for line in connection.execute(
                "SELECT * FROM stock_purchase_lines WHERE purchase_id=? ORDER BY purchase_line_id", (purchase_id,)
            ).fetchall()]
            return purchase
        finally:
            connection.close()

    def dashboard(self, search="", movement_type=None, limit=25):
        connection = connect(self.database_path)
        try:
            ingredients = [dict(row) for row in connection.execute(
                "SELECT i.*,COALESCE(SUM(CASE m.direction WHEN 'IN' THEN m.quantity_micro ELSE -m.quantity_micro END),0) AS stock_micro "
                "FROM ingredients i LEFT JOIN stock_movements m ON m.ingredient_id=i.ingredient_id "
                "GROUP BY i.ingredient_id ORDER BY i.ingredient_name COLLATE NOCASE"
            ).fetchall()]
            term = f"%{search.strip()}%"
            sql = (
                "SELECT m.*,i.base_unit FROM stock_movements m JOIN ingredients i ON i.ingredient_id=m.ingredient_id "
                "WHERE (?='' OR m.ingredient_name_snapshot LIKE ? COLLATE NOCASE) "
                "AND (? IS NULL OR m.movement_type=?) ORDER BY m.occurred_at DESC,m.movement_id DESC LIMIT ?"
            )
            movements = [dict(row) for row in connection.execute(
                sql, (search.strip(), term, movement_type, movement_type, limit)
            ).fetchall()]
            return ingredients, movements
        finally:
            connection.close()

    def list_movements(self, search="", movement_type=None, limit=200):
        _, movements = self.dashboard(search, movement_type, limit)
        return movements
