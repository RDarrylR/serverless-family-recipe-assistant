#!/usr/bin/env python3
"""Audit processed recipes: find duplicates and flag serving count issues."""

import json
import os
import re
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

PROCESSED_DIR = Path(os.environ.get("PROCESSED_DIR", "data/processed/"))
AUDIT_REPORT = PROCESSED_DIR / ".audit_report.json"


def parse_recipe(filepath: Path) -> dict:
    """Extract key fields from a processed recipe markdown file."""
    text = filepath.read_text(errors="replace")

    # Extract title (first H1)
    title_match = re.search(r"^# (.+)$", text, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else filepath.stem

    # Extract servings section
    servings_match = re.search(
        r"## Servings\s*\n(.+?)(?:\n##|\Z)", text, re.DOTALL
    )
    servings_raw = servings_match.group(1).strip() if servings_match else ""

    # Parse numeric serving count
    serving_count = None
    if servings_raw and servings_raw.lower() != "not specified":
        num_match = re.search(r"(\d+)", servings_raw)
        if num_match:
            serving_count = int(num_match.group(1))

    # Extract ingredients for similarity comparison
    ingredients_match = re.search(
        r"## Ingredients\s*\n(.+?)(?:\n##|\Z)", text, re.DOTALL
    )
    ingredients = ingredients_match.group(1).strip() if ingredients_match else ""

    # Get file modification time from source recipe (via manifest) or the md file itself
    mtime = filepath.stat().st_mtime

    return {
        "path": str(filepath),
        "filename": filepath.name,
        "title": title,
        "servings_raw": servings_raw,
        "serving_count": serving_count,
        "ingredients": ingredients,
        "mtime": mtime,
        "size": len(text),
    }


def normalize_title(title: str) -> str:
    """Normalize a recipe title for comparison."""
    # Remove common suffixes like website names, parenthetical notes
    site_names = "|".join([
        "Wholesome Yum", "gnom-gnom", "Low.Carb.*", "Sugar.Free.*",
        "The Big Man.*", "Sally.*", "Food Network.*", "blissfull.*",
        "Life Made.*", "Dinner.*", "So Simple.*", "Easy healthy.*",
        "All Day I Dream.*", "Allrecipes.*", "RecipeTin.*",
        "Rasa Malaysia.*", "Budget Bytes.*", "Cookie and Kate.*",
        "Gimme Some Oven.*", "Taste of Home.*", "Rock Recipes.*",
        "Detoxinista.*", "Fit Foodie.*", "SeriousKeto.*",
        "Mad Creations.*", "Clean Keto.*", "Yellow Glass.*",
        "East Coast Keto.*", "Salt.*Baker.*", "Culinary Hill.*",
        "Diet Doctor.*",
    ])
    title = re.sub(
        rf"\s*[-–—|_]\s*({site_names})$",
        "", title, flags=re.IGNORECASE,
    )
    # Remove parenthetical content
    title = re.sub(r"\s*\([^)]*\)", "", title)
    # Remove special characters and extra whitespace
    title = re.sub(r"[^\w\s]", "", title)
    title = re.sub(r"\s+", " ", title).strip().lower()
    return title


def ingredients_similar(a: str, b: str, threshold: float = 0.5) -> bool:
    """Check if two ingredient lists are similar enough to be the same recipe."""
    if not a.strip() or not b.strip():
        return False
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() >= threshold


def find_duplicates(recipes: list[dict], title_threshold: float = 0.85) -> list[dict]:
    """Find groups of recipes with similar titles AND similar ingredients."""
    # First pass: group by normalized title (exact matches)
    norm_groups = defaultdict(list)
    for r in recipes:
        norm = normalize_title(r["title"])
        norm_groups[norm].append(r)

    # Second pass: fuzzy match remaining singles against each other
    singles = [group[0] for group in norm_groups.values() if len(group) == 1]
    multi_groups = [group for group in norm_groups.values() if len(group) > 1]

    # Fuzzy match singles - require both title similarity AND ingredient overlap
    used = set()
    for i, a in enumerate(singles):
        if i in used:
            continue
        group = [a]
        norm_a = normalize_title(a["title"])
        for j, b in enumerate(singles[i + 1 :], start=i + 1):
            if j in used:
                continue
            norm_b = normalize_title(b["title"])
            title_sim = SequenceMatcher(None, norm_a, norm_b).ratio()
            if title_sim >= title_threshold and ingredients_similar(a["ingredients"], b["ingredients"]):
                group.append(b)
                used.add(j)
        if len(group) > 1:
            multi_groups.append(group)
            used.add(i)

    # Format results - sort each group by mtime (newest first)
    duplicate_groups = []
    for group in multi_groups:
        group.sort(key=lambda r: r["mtime"], reverse=True)
        duplicate_groups.append({
            "keep": group[0]["filename"],
            "remove": [r["filename"] for r in group[1:]],
            "titles": [r["title"] for r in group],
            "count": len(group),
        })

    duplicate_groups.sort(key=lambda g: g["count"], reverse=True)
    return duplicate_groups


def flag_serving_issues(recipes: list[dict]) -> dict:
    """Flag recipes with missing or suspicious serving counts."""
    no_servings = []
    large_servings = []

    for r in recipes:
        if r["serving_count"] is None:
            no_servings.append({
                "filename": r["filename"],
                "title": r["title"],
                "servings_raw": r["servings_raw"],
            })
        elif r["serving_count"] >= 20:
            large_servings.append({
                "filename": r["filename"],
                "title": r["title"],
                "serving_count": r["serving_count"],
                "servings_raw": r["servings_raw"],
            })

    large_servings.sort(key=lambda r: r["serving_count"], reverse=True)

    return {
        "no_servings": no_servings,
        "large_servings": large_servings,
    }


def main():
    if not PROCESSED_DIR.exists():
        print(f"Processed directory not found: {PROCESSED_DIR}")
        return

    md_files = sorted(PROCESSED_DIR.glob("*.md"))
    print(f"Analyzing {len(md_files)} recipes...\n")

    recipes = [parse_recipe(f) for f in md_files]

    # --- Duplicates ---
    duplicates = find_duplicates(recipes)
    print(f"=== DUPLICATE GROUPS ({len(duplicates)} groups) ===\n")
    removable = 0
    for group in duplicates:
        print(f"  KEEP: {group['keep']}")
        for r in group["remove"]:
            print(f"    REMOVE: {r}")
        removable += len(group["remove"])
        print()
    print(f"  Total removable: {removable}\n")

    # --- Serving Issues ---
    issues = flag_serving_issues(recipes)

    print(f"=== NO SERVING COUNT ({len(issues['no_servings'])} recipes) ===\n")
    for r in issues["no_servings"]:
        raw = r["servings_raw"] if r["servings_raw"] else "(empty)"
        print(f"  {r['filename']}")
        print(f"    Title: {r['title']}, Raw: {raw}")
    print()

    print(f"=== LARGE SERVING COUNT (>= 20) ({len(issues['large_servings'])} recipes) ===\n")
    for r in issues["large_servings"]:
        print(f"  {r['filename']}")
        print(f"    Title: {r['title']}, Servings: {r['serving_count']} ({r['servings_raw']})")
    print()

    # --- Save report ---
    report = {
        "total_recipes": len(recipes),
        "duplicate_groups": duplicates,
        "duplicates_removable": removable,
        "no_servings": issues["no_servings"],
        "large_servings": issues["large_servings"],
    }
    AUDIT_REPORT.write_text(json.dumps(report, indent=2))
    print(f"Full report saved to: {AUDIT_REPORT}")
    print(f"\nSummary: {len(recipes)} recipes, {len(duplicates)} duplicate groups ({removable} removable), "
          f"{len(issues['no_servings'])} missing servings, {len(issues['large_servings'])} large servings")


if __name__ == "__main__":
    main()
