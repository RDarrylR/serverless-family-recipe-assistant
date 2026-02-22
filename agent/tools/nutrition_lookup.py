"""Real-time nutrition calculation tool for the recipe agent.

Uses USDA FoodData Central to calculate nutrition for any ingredient list
the user provides. Called by the Strands agent when users ask about
nutrition for specific ingredients or recipes.
"""

import logging
import os
from collections import OrderedDict

from strands import tool

from tools.ingredient_parser import (
    calculate_macros,
    lookup_usda,
    parse_ingredient,
)

logger = logging.getLogger(__name__)

_CACHE_MAX_SIZE = 500


class _LRUCache(OrderedDict):
    """Simple LRU cache backed by OrderedDict."""

    def __getitem__(self, key):
        self.move_to_end(key)
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self.move_to_end(key)
        if len(self) > _CACHE_MAX_SIZE:
            self.popitem(last=False)


_usda_cache = _LRUCache()


def _get_api_key():
    key = os.environ.get("USDA_API_KEY", "")
    if not key:
        return None
    return key


@tool
def calculate_nutrition(ingredients: str, servings: int = 1) -> str:
    """Calculate nutrition for a list of ingredients using USDA FoodData Central.

    Use this when a user asks about the nutrition of a recipe that doesn't have
    nutrition info, wants to know macros for specific ingredients, or wants more
    accurate nutrition than [estimated] values. Also use this when a user asks
    "what are the macros for..." or "how many carbs in..." type questions.

    Args:
        ingredients: Newline-separated list of ingredients with quantities,
                     e.g. "2 cups almond flour\n3 large eggs\n1 tbsp butter"
        servings: Number of servings to divide totals by (default 1)
    """
    api_key = _get_api_key()
    if not api_key:
        return "Error: USDA API key not configured. Cannot calculate nutrition."

    lines = [line.strip() for line in ingredients.strip().split("\n") if line.strip()]
    if not lines:
        return "No ingredients provided. Please provide a list of ingredients with quantities."

    results = []
    total_cal = 0
    total_nc = 0
    total_tc = 0
    total_fat = 0
    total_prot = 0
    total_fib = 0
    unknown_items = []

    for line in lines:
        # Normalize: add leading "- " if not present for the parser
        parse_line = line if line.startswith("-") else f"- {line}"
        parsed = parse_ingredient(parse_line)

        if not parsed:
            unknown_items.append(line)
            continue

        usda_data = lookup_usda(parsed["name"], api_key, _usda_cache)
        if not usda_data:
            unknown_items.append(f"{line} (no USDA match)")
            continue

        macros = calculate_macros(parsed, usda_data)
        if not macros:
            unknown_items.append(f"{line} (could not calculate)")
            continue

        total_cal += macros["calories"]
        total_nc += macros["net_carbs"]
        total_tc += macros["total_carbs"]
        total_fat += macros["fat"]
        total_prot += macros["protein"]
        total_fib += macros["fiber"]

        amount = f"{parsed['quantity']} {parsed['unit']}".strip()
        results.append(
            {
                "ingredient": parsed["name"],
                "amount": amount,
                "grams": macros["grams"],
                "calories": macros["calories"],
                "net_carbs": macros["net_carbs"],
                "total_carbs": macros["total_carbs"],
                "fat": macros["fat"],
                "protein": macros["protein"],
                "fiber": macros["fiber"],
                "usda_match": usda_data.get("food_name", ""),
            }
        )

    if not results and unknown_items:
        return (
            "Could not calculate nutrition for any of the provided ingredients.\n"
            f"Unrecognized items: {', '.join(unknown_items)}\n\n"
            "Try providing quantities with units, e.g. '2 cups almond flour' or '3 large eggs'."
        )

    # Build response table
    output_lines = ["**Nutrition Breakdown [USDA]**\n"]
    output_lines.append("| Ingredient | Amount | Cal | Net Carbs | Total Carbs | Fat | Protein | Fiber |")
    output_lines.append("|------------|--------|-----|-----------|-------------|-----|---------|-------|")

    for r in results:
        output_lines.append(
            f"| {r['ingredient']} | {r['amount']} ({r['grams']}g) "
            f"| {r['calories']} | {r['net_carbs']}g | {r['total_carbs']}g "
            f"| {r['fat']}g | {r['protein']}g | {r['fiber']}g |"
        )

    output_lines.append(
        f"| **Total** | | **{round(total_cal, 1)}** | **{round(total_nc, 1)}g** "
        f"| **{round(total_tc, 1)}g** "
        f"| **{round(total_fat, 1)}g** | **{round(total_prot, 1)}g** | **{round(total_fib, 1)}g** |"
    )

    if servings > 1:
        output_lines.append(
            f"| **Per Serving ({servings})** | "
            f"| {round(total_cal / servings, 1)} | {round(total_nc / servings, 1)}g "
            f"| {round(total_tc / servings, 1)}g "
            f"| {round(total_fat / servings, 1)}g | {round(total_prot / servings, 1)}g "
            f"| {round(total_fib / servings, 1)}g |"
        )

    output_lines.append("\n*Net Carbs = Total Carbs - Fiber*")
    output_lines.append("*Source: USDA FoodData Central*")

    if unknown_items:
        output_lines.append(f"\n**Could not look up:** {', '.join(unknown_items)}")

    return "\n".join(output_lines)
