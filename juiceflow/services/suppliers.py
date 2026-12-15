"""Supplier directory business rules."""

import re

from juiceflow.database.catalog_repositories import SupplierRepository
from juiceflow.utils.errors import NotFoundError, ValidationError
from juiceflow.utils.validation import validate_nonempty, validate_optional_text


STATUSES = ("Active", "Inactive")
_EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$")
_PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9\s().-]{4,28}$")


class SupplierService:
    def __init__(self, repository=None):
        self.repository = repository or SupplierRepository()

    @staticmethod
    def _validated(name, contact_person, phone_number, email, address, notes, status):
        name = validate_nonempty(name, "Supplier name", max_length=120)
        contact_person = validate_optional_text(contact_person, "Contact person", max_length=120)
        phone_number = validate_optional_text(phone_number, "Phone number", max_length=30)
        email = validate_optional_text(email, "Email", max_length=254).lower()
        address = validate_optional_text(address, "Address", max_length=1000)
        notes = validate_optional_text(notes, "Notes", max_length=2000)
        if phone_number:
            digits = sum(character.isdigit() for character in phone_number)
            if not _PHONE_PATTERN.fullmatch(phone_number) or not 7 <= digits <= 15:
                raise ValidationError("Enter a valid phone number with 7 to 15 digits")
        if email and not _EMAIL_PATTERN.fullmatch(email):
            raise ValidationError("Enter a valid email address")
        if status not in STATUSES:
            raise ValidationError("Select Active or Inactive status")
        return name, contact_person, phone_number, email, address, notes, status

    def list_suppliers(self, search="", status=None):
        rows = self.repository.list_all()
        term = (search or "").strip().casefold()
        if term:
            rows = [row for row in rows if term in row["supplier_name"].casefold() or term in row["phone_number"].casefold() or term in row["contact_person"].casefold() or term in row["email"].casefold()]
        if status in STATUSES:
            rows = [row for row in rows if row["status"] == status]
        return rows

    def get_supplier(self, supplier_id):
        row = self.repository.get(supplier_id)
        if row is None:
            raise NotFoundError("Supplier was not found")
        return row

    def create_supplier(self, name, contact_person="", phone_number="", email="", address="", notes="", status="Active"):
        values = self._validated(name, contact_person, phone_number, email, address, notes, status)
        return self.repository.create(values)

    def update_supplier(self, supplier_id, name, contact_person="", phone_number="", email="", address="", notes="", status="Active"):
        values = self._validated(name, contact_person, phone_number, email, address, notes, status)
        updated = self.repository.update(supplier_id, values)
        if not updated:
            raise NotFoundError("Supplier was not found")

    def delete_supplier(self, supplier_id):
        deleted = self.repository.delete(supplier_id)
        if deleted is None:
            raise NotFoundError("Supplier was not found")
        return deleted
