"""Unit tests for recipe pre-processing script."""

from pathlib import Path
from unittest.mock import patch

import pytest


@pytest.fixture
def tmp_dirs(tmp_path):
    """Create temporary source and output directories."""
    source = tmp_path / "source"
    source.mkdir()
    output = tmp_path / "output"
    output.mkdir()
    return source, output


@pytest.fixture
def sample_text_recipe(tmp_dirs):
    """Create a sample text recipe file."""
    source, _ = tmp_dirs
    recipe = source / "test-recipe.txt"
    recipe.write_text(
        "Keto Pancakes\n\n"
        "Ingredients:\n"
        "2 oz cream cheese\n"
        "2 eggs\n"
        "1 tsp cinnamon\n"
        "1 packet stevia\n\n"
        "Directions:\n"
        "Mix all ingredients. Cook on griddle.\n"
    )
    return recipe


class TestFilemd5:
    def test_consistent_hash(self, tmp_path):
        from scripts.preprocess_recipes import file_md5

        f = tmp_path / "test.txt"
        f.write_text("hello world")
        h1 = file_md5(f)
        h2 = file_md5(f)
        assert h1 == h2

    def test_different_content_different_hash(self, tmp_path):
        from scripts.preprocess_recipes import file_md5

        f1 = tmp_path / "a.txt"
        f1.write_text("hello")
        f2 = tmp_path / "b.txt"
        f2.write_text("world")
        assert file_md5(f1) != file_md5(f2)


class TestManifest:
    def test_load_empty_manifest(self, tmp_path, monkeypatch):
        import scripts.preprocess_recipes as pp

        monkeypatch.setattr(pp, "MANIFEST_FILE", tmp_path / ".manifest.json")
        assert pp.load_manifest() == {}

    def test_save_and_load_manifest(self, tmp_path, monkeypatch):
        import scripts.preprocess_recipes as pp

        manifest_path = tmp_path / ".manifest.json"
        monkeypatch.setattr(pp, "MANIFEST_FILE", manifest_path)

        data = {"/path/to/file.pdf": {"md5": "abc123", "output": "/out/file.md"}}
        pp.save_manifest(data)

        loaded = pp.load_manifest()
        assert loaded == data


class TestOutputFilename:
    def test_pdf_to_md(self):
        from scripts.preprocess_recipes import output_filename

        assert output_filename(Path("Keto Bread.pdf")) == "Keto Bread.md"

    def test_txt_to_md(self):
        from scripts.preprocess_recipes import output_filename

        assert output_filename(Path("recipe.txt")) == "recipe.md"


class TestProcessFile:
    @patch("scripts.preprocess_recipes.invoke_bedrock_with_text")
    def test_text_file(self, mock_invoke, sample_text_recipe, monkeypatch):
        from scripts.preprocess_recipes import process_file

        mock_invoke.return_value = "# Keto Pancakes\n\n## Ingredients\n..."

        result = process_file(sample_text_recipe, "test-model")
        assert result is not None
        mock_invoke.assert_called_once()
        call_args = mock_invoke.call_args[0]
        assert "Keto Pancakes" in call_args[0]

    def test_unsupported_extension(self, tmp_dirs):
        from scripts.preprocess_recipes import process_file

        source, _ = tmp_dirs
        f = source / "file.url"
        f.write_text("http://example.com")
        result = process_file(f, "test-model")
        assert result is None
