"""Unit tests for recipe sync script."""

from unittest.mock import MagicMock, patch


class TestFileMd5:
    def test_hash_matches_hashlib(self, tmp_path):
        import hashlib

        from scripts.sync_recipes import file_md5

        f = tmp_path / "test.md"
        content = "# Test Recipe\n\nSome content"
        f.write_text(content)

        expected = hashlib.md5(content.encode()).hexdigest()
        assert file_md5(f) == expected


class TestSyncFiles:
    @patch("scripts.sync_recipes.s3")
    @patch("scripts.sync_recipes.RECIPE_BUCKET", "test-bucket")
    def test_get_s3_etags(self, mock_s3):
        from scripts.sync_recipes import get_s3_etags

        mock_paginator = MagicMock()
        mock_s3.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [
            {
                "Contents": [
                    {"Key": "recipes/bread.md", "ETag": '"abc123"'},
                    {"Key": "recipes/cake.md", "ETag": '"def456"'},
                ]
            }
        ]

        result = get_s3_etags()
        assert result == {"recipes/bread.md": "abc123", "recipes/cake.md": "def456"}

    @patch("scripts.sync_recipes.s3")
    @patch("scripts.sync_recipes.RECIPE_BUCKET", "test-bucket")
    def test_get_s3_etags_empty(self, mock_s3):
        from scripts.sync_recipes import get_s3_etags

        mock_paginator = MagicMock()
        mock_s3.get_paginator.return_value = mock_paginator
        mock_paginator.paginate.return_value = [{"Contents": []}]

        result = get_s3_etags()
        assert result == {}
