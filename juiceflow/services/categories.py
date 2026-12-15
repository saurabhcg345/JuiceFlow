"""Category Master business rules."""

import sqlite3

from juiceflow.database.catalog_repositories import CategoryRepository
from juiceflow.utils.errors import ConflictError, NotFoundError, ValidationError
from juiceflow.utils.validation import validate_nonempty, validate_optional_text


STATUSES = ("Active", "Inactive")


class CategoryService:
    def __init__(self, repository=None):
        self.repository = repository or CategoryRepository()

    @staticmethod
    def _validated(name, description, status):
        name = validate_nonempty(name, "Category name", max_length=80)
        description = validate_optional_text(description, "Description", max_length=500)
        if status not in STATUSES:
            raise ValidationError("Select Active or Inactive status")
        return name, description, status

    def list_categories(self, search="", status=None):
        rows = self.repository.list_all()
        term = (search or "").strip().casefold()
        if term:
            rows = [row for row in rows if term in row["category_name"].casefold() or term in row["description"].casefold()]
        if status in STATUSES:
            rows = [row for row in rows if row["status"] == status]
        return rows

    def get_category(self, category_id):
        row = self.repository.get(category_id)
        if row is None:
            raise NotFoundError("Category was not found")
        return row

    def create_category(self, name, description="", status="Active"):
        values = self._validated(name, description, status)
        try:
            return self.repository.create(*values)
        except sqlite3.IntegrityError as error:
            if "UNIQUE" in str(error).upper():
                raise ConflictError("A category with this name already exists") from error
            raise ValidationError("Category details could not be saved") from error

    def update_category(self, category_id, name, description="", status="Active"):
        values = self._validated(name, description, status)
        try:
            updated = self.repository.update(category_id, *values)
        except sqlite3.IntegrityError as error:
            if "UNIQUE" in str(error).upper():
                raise ConflictError("A category with this name already exists") from error
            raise ValidationError("Category details could not be saved") from error
        if not updated:
            raise NotFoundError("Category was not found")

    def delete_category(self, category_id):
        try:
            product_count = self.repository.delete(category_id)
        except sqlite3.IntegrityError as error:
            raise ConflictError("This category is referenced by products or business records and cannot be deleted. Deactivate it instead.") from error
        if product_count is None:
            raise NotFoundError("Category was not found")
        if product_count:
            raise ConflictError(f"Cannot delete this category: {product_count} product(s) are assigned to it. Deactivate the category instead.")
