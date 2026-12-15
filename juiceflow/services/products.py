"""Product catalog business rules."""

from juiceflow.database.catalog_repositories import CategoryRepository, ProductRepository
from juiceflow.utils.errors import NotFoundError, ValidationError
from juiceflow.utils.money import MAX_SELLING_PRICE_PAISE, validate_paise
from juiceflow.utils.validation import validate_nonempty, validate_optional_text


STATUSES = ("Available", "Unavailable")


class ProductService:
    def __init__(self, repository=None, category_repository=None):
        self.repository = repository or ProductRepository()
        if category_repository is not None:
            self.category_repository = category_repository
        else:
            self.category_repository = CategoryRepository(self.repository.database_path)

    @staticmethod
    def _validated(name, category_id, description, selling_price_paise, status):
        name = validate_nonempty(name, "Product name", max_length=120)
        if isinstance(category_id, bool) or not isinstance(category_id, int) or category_id <= 0:
            raise ValidationError("Select a valid category")
        description = validate_optional_text(description, "Description", max_length=1000)
        try:
            price = validate_paise(selling_price_paise)
        except TypeError as error:
            raise ValidationError("Selling price must be a whole number of paise") from error
        if price <= 0:
            raise ValidationError("Selling price must be greater than zero")
        if price > MAX_SELLING_PRICE_PAISE:
            raise ValidationError("Selling price cannot exceed INR 10,000,000.00")
        if status not in STATUSES:
            raise ValidationError("Select Available or Unavailable status")
        return name, category_id, description, price, status

    def list_products(self, search="", category_id=None, availability_status=None):
        rows = self.repository.list_all()
        term = (search or "").strip().casefold()
        if term:
            rows = [row for row in rows if term in row["product_name"].casefold() or term in row["category_name"].casefold() or term in row["description"].casefold()]
        if category_id is not None:
            rows = [row for row in rows if row["category_id"] == category_id]
        if availability_status in STATUSES:
            rows = [row for row in rows if row["availability_status"] == availability_status]
        return rows

    def get_product(self, product_id):
        row = self.repository.get(product_id)
        if row is None:
            raise NotFoundError("Product was not found")
        return row

    def _validate_category_assignment(self, category_id, *, existing_category_id=None):
        category = self.category_repository.get(category_id)
        if category is None:
            raise ValidationError("Select a category from Category Management")
        if category["status"] == "Inactive" and category_id != existing_category_id:
            raise ValidationError("Select an active category")

    def create_product(self, name, category_id, description, selling_price_paise, availability_status="Available"):
        values = self._validated(name, category_id, description, selling_price_paise, availability_status)
        self._validate_category_assignment(category_id)
        product_id = self.repository.create(*values)
        if product_id is None:
            raise ValidationError("Select an active category")
        return product_id

    def update_product(self, product_id, name, category_id, description, selling_price_paise, availability_status="Available"):
        values = self._validated(name, category_id, description, selling_price_paise, availability_status)
        existing = self.repository.get(product_id)
        if existing is None:
            raise NotFoundError("Product was not found")
        self._validate_category_assignment(category_id, existing_category_id=existing["category_id"])
        updated = self.repository.update(product_id, *values)
        if updated is None:
            raise ValidationError("Select an active category")
        if not updated:
            raise NotFoundError("Product was not found")

    def delete_product(self, product_id):
        deleted = self.repository.delete(product_id)
        if deleted is None:
            raise NotFoundError("Product was not found")
        return deleted
