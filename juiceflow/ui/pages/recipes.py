"""Recipe management screen."""

import streamlit as st

from juiceflow.database.catalog_repositories import ProductRepository
from juiceflow.services.ingredients import IngredientService
from juiceflow.services.recipes import RecipeService
from juiceflow.utils.errors import ConflictError, ValidationError, report_unexpected_error
from juiceflow.utils.quantities import format_quantity
from juiceflow.ui.components import render_page_header


def _error(error, action):
    if isinstance(error, (ValidationError, ConflictError)):
        st.error(str(error))
    else:
        st.error(report_unexpected_error(action, error))


def _line_inputs(prefix, count, active_ingredients, defaults=()):
    lines = []
    ingredient_ids = [row["ingredient_id"] for row in active_ingredients]
    labels = {row["ingredient_id"]: f"{row['ingredient_name']} ({row['base_unit']})" for row in active_ingredients}
    if not ingredient_ids:
        st.info("Create or activate ingredients before adding recipe lines.")
        return lines
    for index in range(count):
        old = defaults[index] if index < len(defaults) else None
        default_id = old["ingredient_id"] if old and old["ingredient_id"] in ingredient_ids else ingredient_ids[min(index, len(ingredient_ids) - 1)]
        cols = st.columns([2, 1, 1])
        selected = cols[0].selectbox(
            f"Ingredient {index + 1}", ingredient_ids,
            index=ingredient_ids.index(default_id), format_func=lambda value: labels[value],
            key=f"{prefix}_ingredient_{index}",
        )
        base_unit = next(row["base_unit"] for row in active_ingredients if row["ingredient_id"] == selected)
        old_quantity = format_quantity(old["quantity_micro"], old["base_unit"]) if old and old["ingredient_id"] == selected else "0.1"
        quantity = cols[1].text_input(
            "Quantity", old_quantity,
            key=f"{prefix}_quantity_{index}",
        )
        cols[2].caption(base_unit)
        lines.append({"ingredient_id": selected, "quantity": quantity, "unit": base_unit})
    return lines


def render_recipes_page(service=None, ingredient_service=None, product_repository=None):
    service = service or RecipeService()
    ingredient_service = ingredient_service or IngredientService()
    product_repository = product_repository or ProductRepository()
    recipes = service.list_recipes()
    products = product_repository.list_all()
    active_ingredients = ingredient_service.list_ingredients(status="Active")
    product_labels = {row["product_id"]: row["product_name"] for row in products}
    render_page_header("Recipe Management", "Keep every drink consistent with a clear ingredient recipe.")
    browse, add, edit, delete = st.tabs(("Recipes", "Add recipe", "Edit recipe", "Delete recipe"))
    with browse:
        if recipes:
            st.dataframe([{"Product": row["product_name"], "Ingredients": row["ingredient_count"], "Instructions": row["instructions"]} for row in recipes], hide_index=True, use_container_width=True)
            selected = st.selectbox("View recipe details", [row["recipe_id"] for row in recipes], format_func=lambda value: next(row["product_name"] for row in recipes if row["recipe_id"] == value), key="view_recipe_id")
            detail = service.get_recipe(selected)
            st.subheader(detail["product_name"])
            for line in detail["ingredients"]:
                st.markdown(f"- **{line['ingredient_name']}**: {format_quantity(line['quantity_micro'], line['unit'])} {line['unit']}" + (" · Inactive" if line["ingredient_status"] == "Inactive" else ""))
            if detail["instructions"]:
                st.caption(detail["instructions"])
        else:
            st.info("No recipes yet. Add a recipe to connect a drink to its ingredients.")
    with add:
        available_products = [row for row in products if row["product_id"] not in {recipe["product_id"] for recipe in recipes}]
        if not available_products:
            st.info("Add a product in Product Management before creating a recipe.")
        elif not active_ingredients:
            st.info("Add or activate ingredients before creating a recipe.")
        else:
            product_id = st.selectbox("Product *", [row["product_id"] for row in available_products], format_func=lambda value: product_labels[value], key="add_recipe_product")
            count = st.number_input("Ingredient lines", min_value=1, max_value=30, value=2, step=1, key="add_recipe_line_count")
            with st.form("add_recipe", clear_on_submit=True):
                instructions = st.text_area("Preparation notes", max_chars=2000)
                lines = _line_inputs("add_recipe", int(count), active_ingredients)
                submitted = st.form_submit_button("Create recipe", type="primary", use_container_width=True)
            if submitted:
                try:
                    recipe_id = service.create_recipe(product_id, instructions, lines)
                except Exception as error:
                    _error(error, "creating recipe")
                else:
                    st.success(f"Recipe created (ID {recipe_id}).")
    with edit:
        if not recipes:
            st.info("Create a recipe before editing.")
        else:
            recipe_labels = {row["recipe_id"]: f"{row['product_name']} · ID {row['recipe_id']}" for row in recipes}
            recipe_id = st.selectbox("Choose recipe", recipe_labels, format_func=lambda value: recipe_labels[value], key="edit_recipe_id")
            current = service.get_recipe(recipe_id)
            inactive_existing = [
                {"ingredient_id": line["ingredient_id"], "ingredient_name": line["ingredient_name"], "base_unit": line["base_unit"]}
                for line in current["ingredients"]
                if line["ingredient_status"] == "Inactive"
            ]
            editable_ingredients = active_ingredients + inactive_existing
            count = st.number_input("Ingredient lines", min_value=1, max_value=30, value=max(1, len(current["ingredients"])), step=1, key=f"edit_recipe_line_count_{recipe_id}")
            with st.form("edit_recipe"):
                product_id = st.selectbox("Product *", list(product_labels), index=list(product_labels).index(current["product_id"]), format_func=lambda value: product_labels[value], key=f"edit_recipe_product_{recipe_id}")
                instructions = st.text_area("Preparation notes", current["instructions"], max_chars=2000, key=f"edit_recipe_instructions_{recipe_id}")
                lines = _line_inputs(f"edit_recipe_{recipe_id}", int(count), editable_ingredients, current["ingredients"])
                submitted = st.form_submit_button("Save recipe", type="primary", use_container_width=True)
            if submitted:
                try:
                    service.update_recipe(recipe_id, product_id, instructions, lines)
                except Exception as error:
                    _error(error, "updating recipe")
                else:
                    st.success("Recipe updated.")
    with delete:
        if not recipes:
            st.info("There are no recipes to delete.")
        else:
            recipe_id = st.selectbox("Choose recipe to delete", recipe_labels, format_func=lambda value: recipe_labels[value], key="delete_recipe_id")
            with st.form("delete_recipe"):
                confirmed = st.checkbox("I confirm this recipe deletion")
                submitted = st.form_submit_button("Delete recipe", type="primary", use_container_width=True)
            if submitted:
                if not confirmed:
                    st.error("Confirm the deletion to continue.")
                else:
                    try:
                        service.delete_recipe(recipe_id)
                    except Exception as error:
                        _error(error, "deleting recipe")
                    else:
                        st.success("Recipe deleted.")
