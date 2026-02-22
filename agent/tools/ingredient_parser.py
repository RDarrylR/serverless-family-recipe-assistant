"""Ingredient parsing and USDA FoodData Central lookup.

Parses recipe ingredient lines into structured data and looks up
nutrition information from the USDA FoodData Central API.

This is a copy of scripts/ingredient_parser.py for use in the
AgentCore runtime. Keep both in sync when making changes.
"""

import json
import logging
import os
import re
from fractions import Fraction
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

USDA_API_BASE = "https://api.nal.usda.gov/fdc/v1/foods/search"
USDA_DATA_TYPES = "Foundation,SR Legacy"

# USDA nutrient IDs
NUTRIENT_IDS = {
    1008: "calories",
    1003: "protein",
    1004: "fat",
    1005: "total_carbs",
    1079: "fiber",
}

# Unit-to-grams conversion for common cooking units.
# For ingredient-specific densities (e.g. flour vs liquid), the USDA
# serving size data is preferred. These are reasonable defaults.
UNIT_TO_ML = {
    "cup": 240,
    "cups": 240,
    "tbsp": 15,
    "tablespoon": 15,
    "tablespoons": 15,
    "tsp": 5,
    "teaspoon": 5,
    "teaspoons": 5,
    "ml": 1,
    "milliliter": 1,
    "milliliters": 1,
    "liter": 1000,
    "liters": 1000,
    "l": 1000,
    "fl oz": 30,
}

UNIT_TO_GRAMS = {
    "oz": 28.35,
    "ounce": 28.35,
    "ounces": 28.35,
    "oz.": 28.35,
    "lb": 453.6,
    "lbs": 453.6,
    "pound": 453.6,
    "pounds": 453.6,
    "g": 1,
    "gram": 1,
    "grams": 1,
    "kg": 1000,
    "kilogram": 1000,
}

# Approximate density (g/ml) for common ingredient categories.
# Used when converting volume units (cups, tbsp) to grams.
DENSITY_MAP = {
    "default": 1.0,  # water-like
    "flour": 0.53,
    "almond flour": 0.48,
    "coconut flour": 0.56,
    "sugar": 0.85,
    "erythritol": 0.8,
    "sweetener": 0.8,
    "butter": 0.91,
    "oil": 0.92,
    "olive oil": 0.92,
    "coconut oil": 0.92,
    "avocado oil": 0.92,
    "cream cheese": 1.02,
    "sour cream": 1.01,
    "heavy cream": 0.98,
    "whipping cream": 0.98,
    "cream": 0.98,
    "milk": 1.03,
    "almond milk": 1.03,
    "coconut milk": 1.01,
    "cheese": 1.05,
    "shredded cheese": 0.5,
    "parmesan": 1.1,
    "cocoa powder": 0.45,
    "cocoa": 0.45,
    "protein powder": 0.5,
    "psyllium husk": 0.29,
    "flaxseed meal": 0.53,
    "chia seeds": 0.65,
    "nuts": 0.6,
    "almonds": 0.6,
    "pecans": 0.45,
    "walnuts": 0.45,
    "peanut butter": 1.09,
    "almond butter": 1.06,
    "mayonnaise": 0.91,
    "broth": 1.0,
    "stock": 1.0,
    "water": 1.0,
    "vinegar": 1.01,
    "soy sauce": 1.1,
    "honey": 1.42,
}

# Count-based units  - these need special handling with per-item weight estimates
COUNT_UNITS = {
    "clove": "clove",
    "cloves": "clove",
    "slice": "slice",
    "slices": "slice",
    "piece": "piece",
    "pieces": "piece",
    "strip": "strip",
    "strips": "strip",
    "stalk": "stalk",
    "stalks": "stalk",
    "head": "head",
    "heads": "head",
    "bunch": "bunch",
    "leaf": "leaf",
    "leaves": "leaf",
    "large": "large",
    "medium": "medium",
    "small": "small",
    "whole": "whole",
    "can": "can",
}

# Approximate weight in grams for count-based items
COUNT_ITEM_WEIGHTS = {
    ("egg", "large"): 50,
    ("egg", "medium"): 44,
    ("egg", "small"): 38,
    ("egg", None): 50,
    ("eggs", None): 50,
    ("garlic", "clove"): 3,
    ("bacon", "slice"): 8,
    ("bacon", "strip"): 8,
    ("avocado", None): 150,
    ("avocado", "medium"): 150,
    ("avocado", "large"): 200,
    ("avocado", "small"): 100,
    ("lemon", None): 60,
    ("lime", None): 44,
    ("onion", None): 150,
    ("onion", "medium"): 150,
    ("onion", "large"): 200,
    ("onion", "small"): 100,
    ("celery", "stalk"): 40,
    ("tomato", None): 123,
    ("tomato", "medium"): 123,
    ("bell pepper", None): 150,
    ("jalapeno", None): 14,
    ("mushroom", None): 18,
}

# Ingredient line regex pattern
# Matches lines like:
#   - 1/2 cup almond flour
#   - 2 large eggs
#   - 1 1/2 tbsp butter
#   - pinch of salt
QUANTITY_PATTERN = re.compile(
    r"^-?\s*"
    r"(\d+[\d/\s.]*(?:/\d+)?)"  # quantity (fractions, decimals, mixed numbers)
    r"\s+"
    r"(cups?|tbsp|tablespoons?|tsp|teaspoons?|oz\.?|ounces?|lbs?|pounds?|g|grams?|kg|ml|"
    r"cloves?|slices?|pieces?|strips?|stalks?|heads?|bunch|lea(?:f|ves)|"
    r"large|medium|small|whole|cans?|fl\s*oz)?"  # optional unit
    r"\s*"
    r"(.+)$",  # ingredient name
    re.IGNORECASE,
)

# Pattern for "pinch of X" or "to taste"  - skip these
SKIP_PATTERN = re.compile(r"^-?\s*(pinch|dash|to taste|as needed|optional|for garnish|for serving)", re.IGNORECASE)


def parse_fraction(s):
    """Parse a string that may contain fractions or mixed numbers into a float.

    Examples:
        "1/2" -> 0.5
        "1 1/2" -> 1.5
        "2" -> 2.0
        "0.5" -> 0.5
    """
    s = s.strip()
    if not s:
        return 0.0

    # Handle mixed numbers like "1 1/2"
    parts = s.split()
    total = 0.0
    for part in parts:
        if "/" in part:
            try:
                total += float(Fraction(part))
            except (ValueError, ZeroDivisionError):
                return 0.0
        else:
            try:
                total += float(part)
            except ValueError:
                return 0.0
    return total


def get_density(ingredient_name):
    """Get approximate density (g/ml) for an ingredient based on name matching."""
    name_lower = ingredient_name.lower()
    for key, density in DENSITY_MAP.items():
        if key in name_lower:
            return density
    return DENSITY_MAP["default"]


def estimate_grams(quantity, unit, ingredient_name):
    """Convert a quantity + unit to grams.

    Returns estimated weight in grams, or None if unable to convert.
    """
    if quantity <= 0:
        return None

    unit_lower = unit.lower().strip() if unit else None

    # Direct gram-based units
    if unit_lower in UNIT_TO_GRAMS:
        return quantity * UNIT_TO_GRAMS[unit_lower]

    # Volume-based units  - convert to ml then apply density
    if unit_lower in UNIT_TO_ML:
        ml = quantity * UNIT_TO_ML[unit_lower]
        density = get_density(ingredient_name)
        return ml * density

    # Count-based units
    if unit_lower in COUNT_UNITS:
        normalized_unit = COUNT_UNITS[unit_lower]
        name_lower = ingredient_name.lower().strip()

        # Look up in count item weights
        for (item, u), weight in COUNT_ITEM_WEIGHTS.items():
            if item in name_lower and (u == normalized_unit or u is None):
                return quantity * weight

        # Default: treat count items as ~50g each (rough estimate)
        return quantity * 50

    # No unit  - might be count items like "3 eggs"
    if unit_lower is None:
        name_lower = ingredient_name.lower().strip()
        for (item, u), weight in COUNT_ITEM_WEIGHTS.items():
            if item in name_lower and u is None:
                return quantity * weight
        # Fallback for unknown count items
        return quantity * 100

    return None


def parse_ingredient(line):
    """Parse an ingredient line into structured data.

    Args:
        line: A single ingredient line, e.g. "1/2 cup almond flour" or "- 1/2 cup almond flour"

    Returns:
        dict with keys: quantity, unit, name, grams, original
        or None if the line can't be parsed
    """
    line = line.strip()
    if not line:
        return None

    # Skip "pinch of", "to taste", etc.
    if SKIP_PATTERN.match(line):
        return None

    match = QUANTITY_PATTERN.match(line)
    if not match:
        return None

    quantity_str, unit, name = match.groups()
    quantity = parse_fraction(quantity_str)
    if quantity <= 0:
        return None

    # Clean up ingredient name  - remove parenthetical notes, "of", etc.
    name = re.sub(r"\s*\(.*?\)\s*", " ", name).strip()
    name = re.sub(r"^of\s+", "", name).strip()
    name = re.sub(r",.*$", "", name).strip()  # Remove everything after comma

    grams = estimate_grams(quantity, unit, name)

    return {
        "quantity": quantity,
        "unit": unit or "",
        "name": name,
        "grams": grams,
        "original": line,
    }


def lookup_usda(ingredient_name, api_key, cache=None):
    """Look up an ingredient in USDA FoodData Central.

    Returns nutrient data per 100g, or None if not found.

    Args:
        ingredient_name: Plain ingredient name (e.g. "almond flour")
        api_key: USDA FoodData Central API key
        cache: Optional dict for caching responses (mutated in place)

    Returns:
        dict with keys: calories, protein, fat, total_carbs, fiber (all per 100g)
        or None if lookup fails
    """
    if cache is None:
        cache = {}

    cache_key = ingredient_name.lower().strip()
    if cache_key in cache:
        return cache[cache_key]

    try:
        response = requests.get(
            USDA_API_BASE,
            params={
                "api_key": api_key,
                "query": ingredient_name,
                "dataType": USDA_DATA_TYPES,
                "pageSize": 5,
            },
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, json.JSONDecodeError) as e:
        logger.warning(f"USDA API error for '{ingredient_name}': {e}")
        cache[cache_key] = None
        return None

    foods = data.get("foods", [])
    if not foods:
        logger.info(f"No USDA results for '{ingredient_name}'")
        cache[cache_key] = None
        return None

    # Use the first result  - typically the best match
    food = foods[0]
    nutrients = {}
    for nutrient in food.get("foodNutrients", []):
        nid = nutrient.get("nutrientId")
        if nid in NUTRIENT_IDS:
            nutrients[NUTRIENT_IDS[nid]] = nutrient.get("value", 0)

    result = {
        "calories": nutrients.get("calories", 0),
        "protein": nutrients.get("protein", 0),
        "fat": nutrients.get("fat", 0),
        "total_carbs": nutrients.get("total_carbs", 0),
        "fiber": nutrients.get("fiber", 0),
        "food_name": food.get("description", ingredient_name),
        "fdc_id": food.get("fdcId"),
    }

    cache[cache_key] = result
    return result


def calculate_macros(parsed_ingredient, usda_data):
    """Calculate macros for a parsed ingredient using USDA per-100g data.

    Args:
        parsed_ingredient: dict from parse_ingredient()
        usda_data: dict from lookup_usda() (per 100g values)

    Returns:
        dict with: calories, protein, fat, total_carbs, fiber, net_carbs
        or None if calculation isn't possible
    """
    if not parsed_ingredient or not usda_data:
        return None

    grams = parsed_ingredient.get("grams")
    if not grams or grams <= 0:
        return None

    factor = grams / 100.0

    calories = round(usda_data["calories"] * factor, 1)
    protein = round(usda_data["protein"] * factor, 1)
    fat = round(usda_data["fat"] * factor, 1)
    total_carbs = round(usda_data["total_carbs"] * factor, 1)
    fiber = round(usda_data["fiber"] * factor, 1)
    net_carbs = round(total_carbs - fiber, 1)

    return {
        "calories": calories,
        "protein": protein,
        "fat": fat,
        "total_carbs": total_carbs,
        "fiber": fiber,
        "net_carbs": net_carbs,
        "grams": round(grams, 1),
    }


def load_cache(cache_path):
    """Load USDA API response cache from disk."""
    if cache_path and Path(cache_path).exists():
        try:
            with open(cache_path) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.warning(f"Failed to load cache: {e}")
    return {}


def save_cache(cache, cache_path):
    """Save USDA API response cache to disk."""
    if not cache_path:
        return
    try:
        Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
        with open(cache_path, "w") as f:
            json.dump(cache, f, indent=2)
    except OSError as e:
        logger.warning(f"Failed to save cache: {e}")


def get_api_key():
    """Get USDA API key from environment."""
    key = os.environ.get("USDA_API_KEY", "")
    if not key:
        raise ValueError(
            "USDA_API_KEY environment variable not set. Get a free key at https://fdc.nal.usda.gov/api-key-signup"
        )
    return key
