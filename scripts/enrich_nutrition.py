"""Enrich recipe nutrition data using USDA FoodData Central.

Reads processed .md recipe files, identifies those with [estimated] or missing
nutrition, recalculates using USDA data, and rewrites the nutrition sections.

Usage:
    uv run --group scripts python scripts/enrich_nutrition.py
    uv run --group scripts python scripts/enrich_nutrition.py --dry-run
    uv run --group scripts python scripts/enrich_nutrition.py --file "2 minute cake.md"
"""

import argparse
import json
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from ingredient_parser import (
    calculate_macros,
    get_api_key,
    load_cache,
    lookup_usda,
    parse_ingredient,
    save_cache,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

PROCESSED_DIR = Path("data/processed")
CACHE_PATH = Path("data/.usda-cache.json")
MANIFEST_PATH = Path("data/processed/.nutrition-manifest.json")


def has_estimated_nutrition(content):
    """Check if a recipe has [estimated] markers or missing nutrition."""
    # Check for [estimated] in nutrition section header
    if re.search(r"## Nutrition.*\[estimated\]", content):
        return True
    # Check for [estimated] in nutrition values
    if re.search(r"\[estimated\]", content):
        return True
    # Check for missing nutrition section
    if "## Nutrition (per serving)" not in content:
        return True
    return False


def parse_servings(content):
    """Extract serving count from recipe markdown."""
    match = re.search(r"## Servings\n(.+)", content)
    if not match:
        return 1
    servings_text = match.group(1).strip()
    if servings_text.lower() in ("not specified", ""):
        return 1
    # Extract first number from the servings text
    num_match = re.search(r"(\d+)", servings_text)
    if num_match:
        return int(num_match.group(1))
    return 1


def extract_ingredients_section(content):
    """Extract the ingredients section from recipe markdown."""
    match = re.search(r"## Ingredients\n(.*?)(?=\n## )", content, re.DOTALL)
    if not match:
        return []
    lines = match.group(1).strip().split("\n")
    return [line for line in lines if line.strip().startswith("-")]


def build_nutrition_section(servings, ingredient_results):
    """Build replacement nutrition and breakdown sections.

    Args:
        servings: Number of servings
        ingredient_results: list of dicts with keys:
            name, amount, macros (dict or None), original

    Returns:
        tuple of (nutrition_per_serving_text, breakdown_table_text)
    """
    total_calories = 0
    total_net_carbs = 0
    total_total_carbs = 0
    total_fat = 0
    total_protein = 0
    total_fiber = 0

    table_rows = []

    for item in ingredient_results:
        macros = item.get("macros")
        if macros:
            cal = macros["calories"]
            nc = macros["net_carbs"]
            tc = macros["total_carbs"]
            fat = macros["fat"]
            prot = macros["protein"]
            fib = macros["fiber"]

            total_calories += cal
            total_net_carbs += nc
            total_total_carbs += tc
            total_fat += fat
            total_protein += prot
            total_fiber += fib

            table_rows.append(f"| {item['name']} | {item['amount']} | {cal} | {nc} | {tc} | {fat} | {prot} | {fib} |")
        else:
            table_rows.append(f"| {item['name']} | {item['amount']} | ? | ? | ? | ? | ? | ? |")

    # Totals
    table_rows.append(
        f"| **Total** | | {round(total_calories, 1)} | {round(total_net_carbs, 1)} "
        f"| {round(total_total_carbs, 1)} | {round(total_fat, 1)} | {round(total_protein, 1)} "
        f"| {round(total_fiber, 1)} |"
    )

    # Per serving
    if servings > 1:
        ps_cal = round(total_calories / servings, 1)
        ps_nc = round(total_net_carbs / servings, 1)
        ps_tc = round(total_total_carbs / servings, 1)
        ps_fat = round(total_fat / servings, 1)
        ps_prot = round(total_protein / servings, 1)
        ps_fib = round(total_fiber / servings, 1)
        table_rows.append(
            f"| **Per Serving ({servings} Servings)** | | {ps_cal} | {ps_nc} | {ps_tc} "
            f"| {ps_fat} | {ps_prot} | {ps_fib} |"
        )
    else:
        ps_cal = round(total_calories, 1)
        ps_nc = round(total_net_carbs, 1)
        ps_tc = round(total_total_carbs, 1)
        ps_fat = round(total_fat, 1)
        ps_prot = round(total_protein, 1)
        ps_fib = round(total_fiber, 1)
        table_rows.append(f"| **Per Serving** | | {ps_cal} | {ps_nc} | {ps_tc} | {ps_fat} | {ps_prot} | {ps_fib} |")

    # Build per-serving section
    nutrition_section = (
        f"## Nutrition (per serving) [USDA]\n"
        f"- Calories: {ps_cal}\n"
        f"- Net Carbs: {ps_nc}g\n"
        f"- Total Carbs: {ps_tc}g\n"
        f"- Fat: {ps_fat}g\n"
        f"- Protein: {ps_prot}g\n"
        f"- Fiber: {ps_fib}g"
    )

    # Build breakdown table
    table_header = (
        "## Ingredient Nutrition Breakdown\n"
        "| Ingredient | Amount | Calories | Net Carbs | Total Carbs | Fat | Protein | Fiber |\n"
        "|------------|--------|----------|-----------|-------------|-----|---------|-------|"
    )
    breakdown_section = table_header + "\n" + "\n".join(table_rows)

    return nutrition_section, breakdown_section


def replace_nutrition_sections(content, nutrition_section, breakdown_section):
    """Replace the nutrition and breakdown sections in recipe markdown."""
    # Replace Nutrition (per serving) section
    # Match from "## Nutrition (per serving)" to the next "##" section
    content = re.sub(
        r"## Nutrition \(per serving\).*?(?=\n## )",
        nutrition_section + "\n\n",
        content,
        flags=re.DOTALL,
    )

    # Replace Ingredient Nutrition Breakdown section
    # Match from "## Ingredient Nutrition Breakdown" to the next "##" section
    content = re.sub(
        r"## Ingredient Nutrition Breakdown.*?(?=\n## )",
        breakdown_section + "\n\n",
        content,
        flags=re.DOTALL,
    )

    return content


def process_recipe(filepath, api_key, cache, dry_run=False, process_all=False):
    """Process a single recipe file and enrich nutrition data.

    Returns:
        dict with enrichment results, or None if skipped
    """
    content = filepath.read_text(encoding="utf-8")
    recipe_name = filepath.stem

    if not process_all and not has_estimated_nutrition(content):
        logger.info(f"SKIP: {recipe_name}  - no [estimated] markers")
        return None

    servings = parse_servings(content)
    ingredient_lines = extract_ingredients_section(content)

    if not ingredient_lines:
        logger.warning(f"SKIP: {recipe_name}  - no ingredients found")
        return None

    logger.info(f"Processing: {recipe_name} ({len(ingredient_lines)} ingredients, {servings} servings)")

    ingredient_results = []
    success_count = 0
    fail_count = 0

    for line in ingredient_lines:
        parsed = parse_ingredient(line)
        if not parsed:
            # Unparseable ingredient (pinch, to taste, etc.)  - keep as unknown
            # Extract name from the line for display
            name = re.sub(r"^-\s+", "", line).strip()
            ingredient_results.append({"name": name, "amount": "", "macros": None, "original": line})
            fail_count += 1
            continue

        usda_data = lookup_usda(parsed["name"], api_key, cache)
        if not usda_data:
            logger.info(f"  No USDA data for: {parsed['name']}")
            ingredient_results.append(
                {
                    "name": parsed["name"],
                    "amount": f"{parsed['quantity']} {parsed['unit']}".strip(),
                    "macros": None,
                    "original": line,
                }
            )
            fail_count += 1
            continue

        macros = calculate_macros(parsed, usda_data)
        if macros:
            ingredient_results.append(
                {
                    "name": parsed["name"],
                    "amount": f"{parsed['quantity']} {parsed['unit']}".strip(),
                    "macros": macros,
                    "usda_food": usda_data.get("food_name", ""),
                    "original": line,
                }
            )
            success_count += 1
        else:
            ingredient_results.append(
                {
                    "name": parsed["name"],
                    "amount": f"{parsed['quantity']} {parsed['unit']}".strip(),
                    "macros": None,
                    "original": line,
                }
            )
            fail_count += 1

    nutrition_section, breakdown_section = build_nutrition_section(servings, ingredient_results)

    if dry_run:
        logger.info(f"  DRY RUN  - would rewrite nutrition for {recipe_name}")
        logger.info(f"  {success_count} ingredients resolved, {fail_count} unresolved")
        print(f"\n--- {recipe_name} ---")
        print(nutrition_section)
        print()
        print(breakdown_section)
        print()
    else:
        new_content = replace_nutrition_sections(content, nutrition_section, breakdown_section)
        filepath.write_text(new_content, encoding="utf-8")
        logger.info(f"  Wrote enriched nutrition for {recipe_name}")

    return {
        "recipe": recipe_name,
        "file": filepath.name,
        "servings": servings,
        "ingredients_total": len(ingredient_lines),
        "ingredients_resolved": success_count,
        "ingredients_unresolved": fail_count,
        "enriched_at": datetime.now(timezone.utc).isoformat(),
    }


def load_manifest():
    """Load the nutrition enrichment manifest."""
    if MANIFEST_PATH.exists():
        try:
            with open(MANIFEST_PATH) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {"recipes": {}}


def save_manifest(manifest):
    """Save the nutrition enrichment manifest."""
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(MANIFEST_PATH, "w") as f:
        json.dump(manifest, f, indent=2)


def main():
    parser = argparse.ArgumentParser(description="Enrich recipe nutrition using USDA FoodData Central")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing files")
    parser.add_argument("--file", type=str, help="Process a single recipe file (name or path)")
    parser.add_argument("--limit", type=int, help="Limit number of recipes to process")
    parser.add_argument("--force", action="store_true", help="Re-process even previously enriched recipes")
    parser.add_argument("--all", action="store_true", help="Process all recipes, not just [estimated] ones")
    args = parser.parse_args()

    try:
        api_key = get_api_key()
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)

    cache = load_cache(CACHE_PATH)
    manifest = load_manifest()

    if args.file:
        # Process a single file
        filepath = Path(args.file)
        if not filepath.is_absolute():
            filepath = PROCESSED_DIR / filepath
        if not filepath.exists():
            logger.error(f"File not found: {filepath}")
            sys.exit(1)
        files = [filepath]
    else:
        # Process all .md files in processed directory
        if not PROCESSED_DIR.exists():
            logger.error(f"Processed directory not found: {PROCESSED_DIR}")
            sys.exit(1)
        files = sorted(PROCESSED_DIR.glob("*.md"))

    if not files:
        logger.info("No recipe files found.")
        return

    logger.info(f"Found {len(files)} recipe file(s) to check")

    enriched_count = 0
    skipped_count = 0

    for filepath in files:
        # Skip if already enriched (unless --force)
        if not args.force and filepath.name in manifest.get("recipes", {}):
            logger.info(f"SKIP: {filepath.stem}  - already enriched (use --force to re-process)")
            skipped_count += 1
            continue

        result = process_recipe(filepath, api_key, cache, dry_run=args.dry_run, process_all=args.all)

        if result:
            enriched_count += 1
            if not args.dry_run:
                manifest.setdefault("recipes", {})[filepath.name] = result
                save_manifest(manifest)
                save_cache(cache, CACHE_PATH)
        else:
            skipped_count += 1

        if args.limit and enriched_count >= args.limit:
            logger.info(f"Reached limit of {args.limit} recipes")
            break

    # Final cache save
    save_cache(cache, CACHE_PATH)

    logger.info(f"\nDone. Enriched: {enriched_count}, Skipped: {skipped_count}")
    if args.dry_run:
        logger.info("(Dry run  - no files were modified)")


if __name__ == "__main__":
    main()
