# Recipe Pipeline Scripts

Five scripts handle the full lifecycle of recipe data: extraction from source files, nutrition enrichment, quality auditing, upload to S3, and ingredient parsing.

All scripts are in the `scripts/` directory and run via `uv run` (Python 3.13+). Environment variables are read from `.env` in the project root.

---

## preprocess_recipes.py

Converts raw recipe files (PDFs, images, DOCX, XLSX, CSV, text) into structured markdown using Bedrock's multimodal LLM. This is the first step in the pipeline.

### How it works

1. Scans `RECIPE_SOURCE_DIR` for supported file types
2. Skips files already processed (tracked via `.manifest.json` by MD5 hash) and excluded files (`.exclude.json`)
3. PDFs are rendered to images via PyMuPDF, then sent to the Bedrock Converse API
4. Images are sent directly to the multimodal model
5. Text/DOCX/XLSX/CSV files are extracted as text and sent to the model
6. The LLM returns structured markdown with title, ingredients, instructions, nutrition, and tags
7. If Bedrock's content filter blocks an image-based request, the script falls back to text extraction
8. Output is written to `PROCESSED_DIR` (default: `data/processed/`)

### Supported file types

| Type | Extensions |
|------|-----------|
| Images | `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp` |
| PDF | `.pdf` |
| Text | `.txt`, `.text` |
| Documents | `.docx` |
| Spreadsheets | `.xlsx`, `.csv` |
| Skipped | `.url`, `.htm`, `.html`, `.lnk` |

### CLI flags

| Flag | Description |
|------|-------------|
| `--file NAME` | Process a single file by name (case-insensitive search) |
| `--limit N` | Process at most N files |
| `--force` | Reprocess all files, ignoring the manifest cache |
| `--model-id ID` | Bedrock model ID (default: `PREPROCESSING_MODEL_ID` env var, or `us.amazon.nova-lite-v1:0`) |
| `--source-dir PATH` | Source recipe directory (default: `RECIPE_SOURCE_DIR` env var) |
| `--output-dir PATH` | Output directory (default: `PROCESSED_DIR` env var, or `data/processed/`) |
| `--exclude NAME` | Add a source filename to `.exclude.json` and exit (prevents future processing) |

### Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `RECIPE_SOURCE_DIR` | - | Path to raw recipe files (PDFs, images, etc.) |
| `PROCESSED_DIR` | `data/processed/` | Output directory for processed markdown |
| `PREPROCESSING_MODEL_ID` | `us.amazon.nova-lite-v1:0` | Bedrock model for extraction |
| `AWS_REGION` | `us-east-1` | AWS region |
| `AWS_PROFILE` | - | AWS CLI profile (optional) |

### Tracking files

| File | Purpose |
|------|---------|
| `data/processed/.manifest.json` | Maps source file paths to MD5 hashes and output paths. Used for incremental processing. |
| `data/processed/.blocked.json` | Files blocked by Bedrock's content filter. |
| `data/processed/.exclude.json` | Source filenames to skip permanently (duplicates, non-recipes). |

### Make targets

```bash
make preprocess                          # Process all new/changed files
make preprocess-single FILE="recipe.pdf" # Process one file
make preprocess-limit LIMIT=10           # Process at most 10 files
make preprocess-force                    # Reprocess everything (ignore manifest)
```

---

## enrich_nutrition.py

Replaces LLM-estimated nutrition with USDA FoodData Central data. Reads processed `.md` files, parses ingredients, looks up each in the USDA database, and rewrites the nutrition sections.

### How it works

1. Scans `data/processed/*.md` for recipes with `[estimated]` markers or missing nutrition
2. Parses each ingredient line using `ingredient_parser.py` (quantity, unit, name)
3. Looks up each ingredient in USDA FoodData Central (Foundation + SR Legacy data types)
4. Converts from USDA per-100g values to actual recipe quantities using unit conversion tables
5. Rewrites the `## Nutrition (per serving)` and `## Ingredient Nutrition Breakdown` sections
6. Replaces `[estimated]` markers with `[USDA]`
7. Tracks enriched recipes in `.nutrition-manifest.json`

### CLI flags

| Flag | Description |
|------|-------------|
| `--file NAME` | Process a single recipe file (name or path) |
| `--limit N` | Process at most N recipes |
| `--dry-run` | Preview changes without writing files |
| `--force` | Re-process even previously enriched recipes |
| `--all` | Process all recipes, not just `[estimated]` ones |

### Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `USDA_API_KEY` | - | **Required.** Free key from [USDA API signup](https://fdc.nal.usda.gov/api-key-signup) |

### Tracking files

| File | Purpose |
|------|---------|
| `data/processed/.nutrition-manifest.json` | Tracks which recipes have been enriched and when. |
| `data/.usda-cache.json` | Caches USDA API responses to avoid redundant lookups. |

### Make targets

```bash
make enrich-nutrition                              # Enrich all [estimated] recipes
make enrich-nutrition FILE="2 minute cake.md"      # Enrich one recipe
make enrich-nutrition FILE="2 minute cake.md" DRY_RUN=1  # Preview without writing
make enrich-nutrition ALL=1 FORCE=1                # Re-enrich everything
make enrich-nutrition LIMIT=5                      # Enrich at most 5 recipes
```

---

## audit_recipes.py

Finds duplicate recipes and flags serving count issues in the processed markdown collection. No CLI flags - it processes everything in `PROCESSED_DIR`.

### How it works

1. Parses all `.md` files in `data/processed/` - extracts title, servings, and ingredients
2. **Duplicate detection**: Two passes
   - Exact match on normalized titles (strips website names, parenthetical notes, special characters)
   - Fuzzy match on remaining singles (title similarity >= 0.85 AND ingredient similarity >= 0.5)
3. **Serving issues**: Flags recipes with missing serving counts or suspiciously large values (>= 20)
4. Prints a summary to stdout and saves a full JSON report to `.audit_report.json`

### Duplicate handling workflow

The audit script identifies duplicates but doesn't delete them. Typical workflow:

```bash
make audit                    # See duplicate groups
# Review the output, then exclude duplicates from future processing:
uv run --group scripts python scripts/preprocess_recipes.py --exclude "duplicate-recipe.pdf"
# Delete the duplicate markdown file:
rm "data/processed/duplicate-recipe.md"
make sync                     # Re-upload and re-index
```

### Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PROCESSED_DIR` | `data/processed/` | Directory containing processed markdown files |

### Output

| File | Purpose |
|------|---------|
| `data/processed/.audit_report.json` | Full audit results (duplicate groups, missing servings, large servings) |

### Make target

```bash
make audit
```

---

## sync_recipes.py

Uploads processed markdown files to S3 and triggers a Bedrock Knowledge Base ingestion job. Only uploads files that have changed (compared by MD5 hash vs S3 ETag).

### How it works

1. Lists all `.md` files in `data/processed/`
2. Compares local MD5 hashes against S3 ETags - only uploads new or changed files
3. Uploads to `s3://{RECIPE_BUCKET}/recipes/`
4. If any files were uploaded, triggers a KB ingestion job and polls until complete
5. Prints ingestion statistics (documents scanned, indexed, modified, failed)

### CLI flags

| Flag | Description |
|------|-------------|
| `--force-ingest` | Trigger KB ingestion even if no files were uploaded |

### Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `RECIPE_BUCKET` | - | **Required.** S3 bucket for recipe markdown (from `terraform output`) |
| `BEDROCK_KB_ID` | - | **Required.** Bedrock Knowledge Base ID (from `terraform output`) |
| `BEDROCK_DATA_SOURCE_ID` | - | **Required.** KB data source ID (from `terraform output`) |
| `PROCESSED_DIR` | `data/processed/` | Directory containing processed markdown files |
| `AWS_REGION` | `us-east-1` | AWS region |
| `AWS_PROFILE` | - | AWS CLI profile (optional) |

### Make target

```bash
make sync
```

---

## ingredient_parser.py

Shared library used by both `enrich_nutrition.py` and the agent's `calculate_nutrition` tool. Parses ingredient lines into structured data and looks up nutrition in the USDA FoodData Central API.

A copy lives at `agent/tools/ingredient_parser.py` for the AgentCore runtime. Keep both in sync when making changes.

### Key functions

| Function | Description |
|----------|-------------|
| `parse_ingredient(line)` | Parses "1/2 cup almond flour" into `{quantity, unit, name, grams}` |
| `lookup_usda(name, api_key, cache)` | Queries USDA FoodData Central, returns nutrient data per 100g |
| `calculate_macros(parsed, usda_data)` | Calculates calories, net carbs, total carbs, fat, protein, fiber |
| `estimate_grams(qty, unit, name)` | Converts quantity + unit to grams using density and weight tables |
| `load_cache(path)` / `save_cache(cache, path)` | Disk-based JSON cache for USDA API responses |
| `get_api_key()` | Reads `USDA_API_KEY` from environment |

### Ingredient parsing

Handles common formats:
- `- 1/2 cup almond flour` (volume with density conversion)
- `- 2 large eggs` (count-based with per-item weight lookup)
- `- 4 oz cream cheese` (weight-based direct conversion)
- `- 1 1/2 tbsp butter` (mixed fractions)

Skips unparseable lines: "pinch of salt", "to taste", "as needed", "for garnish".

### Unit conversion

Volume units are converted to grams using ingredient-specific density values (e.g., almond flour = 0.48 g/ml, butter = 0.91 g/ml). Count-based items use a weight lookup table (e.g., 1 large egg = 50g, 1 clove garlic = 3g).

---

## Typical pipeline workflow

```bash
# 1. Convert raw recipes to markdown
make preprocess

# 2. Check for duplicates and quality issues
make audit

# 3. Enrich nutrition with USDA data (optional but recommended)
make enrich-nutrition

# 4. Upload to S3 and index in Knowledge Base
make sync
```

### Adding a single new recipe

```bash
# Drop the file into your RECIPE_SOURCE_DIR, then:
make preprocess-single FILE="My New Recipe.pdf"
# Review the output in data/processed/
make enrich-nutrition FILE="My New Recipe.md" DRY_RUN=1
make enrich-nutrition FILE="My New Recipe.md"
make sync
```
