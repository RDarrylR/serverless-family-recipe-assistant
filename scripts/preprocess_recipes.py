#!/usr/bin/env python3
"""Pre-process recipe files into clean structured markdown using Bedrock multimodal models."""

import argparse
import hashlib
import json
import logging
import os
import sys
from pathlib import Path

import boto3

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# Configuration
SOURCE_DIR = Path(os.environ.get("RECIPE_SOURCE_DIR", "recipes/"))
OUTPUT_DIR = Path(os.environ.get("PROCESSED_DIR", "data/processed/"))
MANIFEST_FILE = OUTPUT_DIR / ".manifest.json"
BLOCKED_FILE = OUTPUT_DIR / ".blocked.json"
EXCLUDE_FILE = OUTPUT_DIR / ".exclude.json"
MODEL_ID = os.environ.get("PREPROCESSING_MODEL_ID", "us.amazon.nova-lite-v1:0")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
AWS_PROFILE = os.environ.get("AWS_PROFILE")

# Supported file extensions
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
PDF_EXTENSIONS = {".pdf"}
TEXT_EXTENSIONS = {".txt", ".text"}
DOCX_EXTENSIONS = {".docx"}
XLSX_EXTENSIONS = {".xlsx"}
CSV_EXTENSIONS = {".csv"}
SKIP_EXTENSIONS = {".url", ".htm", ".html", ".lnk"}

SUPPORTED_EXTENSIONS = (
    IMAGE_EXTENSIONS | PDF_EXTENSIONS | TEXT_EXTENSIONS
    | DOCX_EXTENSIONS | XLSX_EXTENSIONS | CSV_EXTENSIONS
)

EXTRACTION_PROMPT = """Extract the recipe from this document. \
Return it as structured markdown with these exact sections.

Ignore any ads, navigation menus, cookie banners, sidebars, and non-recipe content.

IMPORTANT: You MUST provide complete nutrition data. If the source includes \
nutrition info, use those values. If NOT included, estimate macros from the \
ingredients using USDA data. Mark estimated values with [estimated].

Output format:

# {Recipe Name}

## Description
{Brief description}

## Servings
{Number or "Not specified"}

## Prep Time / Cook Time
{Times or "Not specified"}

## Ingredients
- {ingredient with quantity}

## Instructions
1. {step}

## Nutrition (per serving)
- Calories: {kcal}
- Net Carbs: {g}
- Total Carbs: {g}
- Fat: {g}
- Protein: {g}
- Fiber: {g}

## Ingredient Nutrition Breakdown
| Ingredient | Amount | Calories | Net Carbs | Fat | Protein | Fiber |
|------------|--------|----------|-----------|-----|---------|-------|
| {ingredient} | {qty} | {kcal} | {g} | {g} | {g} | {g} |
| **Total** | | {kcal} | {g} | {g} | {g} | {g} |
| **Per Serving** | | {kcal} | {g} | {g} | {g} | {g} |

## Notes
{Tips, variations, storage instructions}

## Source
{Original source/URL if visible, or "Unknown"}

## Tags
{Comma-separated: keto, low-carb, dessert, bread, main-dish, etc.}"""


session = (
    boto3.Session(profile_name=AWS_PROFILE, region_name=AWS_REGION)
    if AWS_PROFILE
    else boto3.Session(region_name=AWS_REGION)
)
bedrock = session.client("bedrock-runtime")


def file_md5(filepath: Path) -> str:
    """Calculate MD5 hash of a file."""
    h = hashlib.md5()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest() -> dict:
    """Load the processing manifest."""
    if MANIFEST_FILE.exists():
        return json.loads(MANIFEST_FILE.read_text())
    return {}


def save_manifest(manifest: dict):
    """Save the processing manifest."""
    MANIFEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_FILE.write_text(json.dumps(manifest, indent=2))


def output_filename(source_path: Path) -> str:
    """Generate output filename from source path."""
    return source_path.stem + ".md"


def pdf_to_images(filepath: Path) -> list[bytes]:
    """Render PDF pages as PNG images using PyMuPDF."""
    import pymupdf

    images = []
    doc = pymupdf.open(filepath)
    for page_num in range(len(doc)):
        page = doc[page_num]
        # Render at 2x resolution for better OCR
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2))
        images.append(pix.tobytes("png"))
    doc.close()
    return images


def pdf_to_text(filepath: Path) -> str:
    """Extract text from PDF using PyMuPDF."""
    import pymupdf

    doc = pymupdf.open(filepath)
    text = []
    for page in doc:
        text.append(page.get_text())
    doc.close()
    return "\n\n".join(text)


def read_docx(filepath: Path) -> str:
    """Extract text from a DOCX file."""
    from docx import Document

    doc = Document(filepath)
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    return "\n\n".join(paragraphs)


def read_xlsx(filepath: Path) -> str:
    """Extract text from an XLSX file."""
    from openpyxl import load_workbook

    wb = load_workbook(filepath, read_only=True)
    lines = []
    for sheet in wb.worksheets:
        lines.append(f"Sheet: {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            cells = [str(c) if c is not None else "" for c in row]
            lines.append(" | ".join(cells))
    wb.close()
    return "\n".join(lines)


def read_csv(filepath: Path) -> str:
    """Read a CSV file as text."""
    return filepath.read_text(errors="replace")


class ContentFilteredError(Exception):
    """Raised when Bedrock's content filter blocks the request."""
    pass


def load_exclude() -> dict:
    """Load the exclusion list (source filenames to skip)."""
    if EXCLUDE_FILE.exists():
        return json.loads(EXCLUDE_FILE.read_text())
    return {}


def load_blocked() -> dict:
    """Load the blocked files list."""
    if BLOCKED_FILE.exists():
        return json.loads(BLOCKED_FILE.read_text())
    return {}


def save_blocked(blocked: dict):
    """Save the blocked files list."""
    BLOCKED_FILE.parent.mkdir(parents=True, exist_ok=True)
    BLOCKED_FILE.write_text(json.dumps(blocked, indent=2))


def check_response_for_block(response: dict) -> str:
    """Extract text from Bedrock response, raising if content was filtered."""
    stop_reason = response.get("stopReason", "")
    output_text = response["output"]["message"]["content"][0]["text"]

    if stop_reason == "content_filtered" or "blocked by our content filters" in output_text.lower():
        raise ContentFilteredError(output_text)

    return output_text


def invoke_bedrock_with_images(images: list[bytes], model_id: str) -> str:
    """Send images to Bedrock converse API for recipe extraction."""
    content = []
    for img_bytes in images:
        content.append({
            "image": {
                "format": "png",
                "source": {"bytes": img_bytes},
            }
        })
    content.append({"text": EXTRACTION_PROMPT})

    response = bedrock.converse(
        modelId=model_id,
        messages=[{"role": "user", "content": content}],
        inferenceConfig={"maxTokens": 4096, "temperature": 0.1},
    )

    return check_response_for_block(response)


def invoke_bedrock_with_text(text: str, model_id: str) -> str:
    """Send text to Bedrock converse API for recipe structuring."""
    prompt = f"{EXTRACTION_PROMPT}\n\n---\n\nDocument content:\n\n{text}"

    response = bedrock.converse(
        modelId=model_id,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": 4096, "temperature": 0.1},
    )

    return check_response_for_block(response)


def detect_image_format(img_bytes: bytes, ext: str) -> str:
    """Detect actual image format from file magic bytes, falling back to extension."""
    if img_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if img_bytes[:2] == b"\xff\xd8":
        return "jpeg"
    if img_bytes[:4] == b"GIF8":
        return "gif"
    if img_bytes[:4] == b"RIFF" and img_bytes[8:12] == b"WEBP":
        return "webp"
    return "jpeg" if ext in {".jpg", ".jpeg"} else ext.lstrip(".")


def process_file(filepath: Path, model_id: str) -> str | None:
    """Process a single recipe file and return structured markdown."""
    ext = filepath.suffix.lower()

    if ext in PDF_EXTENSIONS:
        logger.info(f"  Processing PDF: {filepath.name}")
        images = pdf_to_images(filepath)
        if not images:
            logger.warning(f"  No pages found in PDF: {filepath.name}")
            return None
        try:
            return invoke_bedrock_with_images(images, model_id)
        except ContentFilteredError:
            logger.warning(f"  Content filter blocked images for {filepath.name}, retrying with text extraction...")
            text = pdf_to_text(filepath)
            if text.strip():
                return invoke_bedrock_with_text(text, model_id)
            raise

    elif ext in IMAGE_EXTENSIONS:
        logger.info(f"  Processing image: {filepath.name}")
        img_bytes = filepath.read_bytes()
        fmt = detect_image_format(img_bytes, ext)
        # For single images, wrap in list
        content = [
            {
                "image": {
                    "format": fmt,
                    "source": {"bytes": img_bytes},
                }
            },
            {"text": EXTRACTION_PROMPT},
        ]
        response = bedrock.converse(
            modelId=model_id,
            messages=[{"role": "user", "content": content}],
            inferenceConfig={"maxTokens": 4096, "temperature": 0.1},
        )
        return response["output"]["message"]["content"][0]["text"]

    elif ext in TEXT_EXTENSIONS:
        logger.info(f"  Processing text: {filepath.name}")
        text = filepath.read_text(errors="replace")
        return invoke_bedrock_with_text(text, model_id)

    elif ext in DOCX_EXTENSIONS:
        logger.info(f"  Processing DOCX: {filepath.name}")
        text = read_docx(filepath)
        return invoke_bedrock_with_text(text, model_id)

    elif ext in XLSX_EXTENSIONS:
        logger.info(f"  Processing XLSX: {filepath.name}")
        text = read_xlsx(filepath)
        return invoke_bedrock_with_text(text, model_id)

    elif ext in CSV_EXTENSIONS:
        logger.info(f"  Processing CSV: {filepath.name}")
        text = read_csv(filepath)
        return invoke_bedrock_with_text(text, model_id)

    else:
        logger.warning(f"  Unsupported file type: {filepath.name} ({ext})")
        return None


def main():
    parser = argparse.ArgumentParser(description="Pre-process recipe files into structured markdown")
    parser.add_argument("--file", type=str, help="Process a single file by name")
    parser.add_argument("--limit", type=int, help="Limit number of files to process")
    parser.add_argument("--force", action="store_true", help="Reprocess all files (ignore manifest)")
    parser.add_argument("--model-id", type=str, default=MODEL_ID, help=f"Bedrock model ID (default: {MODEL_ID})")
    parser.add_argument("--source-dir", type=str, default=str(SOURCE_DIR), help="Source recipe directory")
    parser.add_argument("--output-dir", type=str, default=str(OUTPUT_DIR), help="Output directory for processed files")
    parser.add_argument("--exclude", type=str, help="Add a source filename to the exclusion list and exit")
    args = parser.parse_args()

    source_dir = Path(args.source_dir)
    output_dir = Path(args.output_dir)
    model_id = args.model_id

    # Handle --exclude: add a file to the exclusion list and exit
    if args.exclude:
        output_dir.mkdir(parents=True, exist_ok=True)
        exclude_list = load_exclude()
        exclude_list[args.exclude] = "manual"
        EXCLUDE_FILE.write_text(json.dumps(exclude_list, indent=2, sort_keys=True))
        logger.info(f"Added '{args.exclude}' to exclusion list ({len(exclude_list)} total)")
        return

    if not source_dir.exists():
        logger.error(f"Source directory does not exist: {source_dir}")
        sys.exit(1)

    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = {} if args.force else load_manifest()

    # Collect files to process
    if args.file:
        target = source_dir / args.file
        if not target.exists():
            # Try case-insensitive search
            matches = [f for f in source_dir.iterdir() if f.name.lower() == args.file.lower()]
            if matches:
                target = matches[0]
            else:
                logger.error(f"File not found: {args.file}")
                sys.exit(1)
        files = [target]
    else:
        files = sorted(
            f for f in source_dir.iterdir()
            if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
        )

    logger.info(f"Found {len(files)} supported files in {source_dir}")

    # Filter excluded files (duplicates, non-recipes, etc.)
    exclude_list = load_exclude()
    if exclude_list:
        before = len(files)
        files = [f for f in files if f.name not in exclude_list]
        excluded = before - len(files)
        if excluded:
            logger.info(f"Skipped {excluded} excluded files (duplicates/non-recipes)")

    # Filter already-processed files
    to_process = []
    for f in files:
        md5 = file_md5(f)
        key = str(f)
        if key in manifest and manifest[key]["md5"] == md5:
            continue
        to_process.append((f, md5))

    if not to_process:
        logger.info("All files already processed. Use --force to reprocess.")
        return

    if args.limit:
        to_process = to_process[:args.limit]

    logger.info(f"Processing {len(to_process)} files with model {model_id}")

    blocked = load_blocked()
    processed = 0
    errors = 0
    blocked_count = 0

    for filepath, md5 in to_process:
        try:
            result = process_file(filepath, model_id)
            if result:
                out_path = output_dir / output_filename(filepath)
                out_path.write_text(result)
                manifest[str(filepath)] = {"md5": md5, "output": str(out_path)}
                save_manifest(manifest)
                processed += 1
                logger.info(f"  [{processed}/{len(to_process)}] Saved: {out_path.name}")
            else:
                errors += 1
        except ContentFilteredError:
            logger.warning(f"  BLOCKED by content filter: {filepath.name}")
            blocked[str(filepath)] = {"md5": md5, "reason": "content_filter"}
            save_blocked(blocked)
            blocked_count += 1
        except Exception as e:
            logger.error(f"  Error processing {filepath.name}: {e}")
            errors += 1

    skipped = len(files) - len(to_process)
    logger.info(
        f"Done. Processed: {processed}, Errors: {errors}, "
        f"Blocked: {blocked_count}, Skipped: {skipped}"
    )


if __name__ == "__main__":
    main()
