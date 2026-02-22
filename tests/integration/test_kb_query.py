"""Integration tests for Knowledge Base queries.

These tests require:
- A deployed Knowledge Base with indexed recipes
- BEDROCK_KB_ID environment variable set
- Valid AWS credentials

Run with: uv run pytest tests/integration/ -v
"""

import os

import boto3
import pytest

KB_ID = os.environ.get("BEDROCK_KB_ID", "")

pytestmark = pytest.mark.skipif(not KB_ID, reason="BEDROCK_KB_ID not set - skipping integration tests")


@pytest.fixture
def bedrock_agent_runtime():
    return boto3.client("bedrock-agent-runtime", region_name=os.environ.get("AWS_REGION", "us-east-1"))


class TestKBRetrieval:
    def test_basic_recipe_query(self, bedrock_agent_runtime):
        """Query for a common recipe type and verify results returned."""
        response = bedrock_agent_runtime.retrieve(
            knowledgeBaseId=KB_ID,
            retrievalQuery={"text": "keto bread"},
            retrievalConfiguration={"vectorSearchConfiguration": {"numberOfResults": 5}},
        )
        results = response.get("retrievalResults", [])
        assert len(results) > 0, "Expected at least one result for 'keto bread'"

    def test_ingredient_search(self, bedrock_agent_runtime):
        """Search by ingredient."""
        response = bedrock_agent_runtime.retrieve(
            knowledgeBaseId=KB_ID,
            retrievalQuery={"text": "recipes with almond flour"},
            retrievalConfiguration={"vectorSearchConfiguration": {"numberOfResults": 5}},
        )
        results = response.get("retrievalResults", [])
        assert len(results) > 0, "Expected results for 'recipes with almond flour'"

    def test_retrieve_and_generate(self, bedrock_agent_runtime):
        """Test RetrieveAndGenerate for a natural language query."""
        response = bedrock_agent_runtime.retrieve_and_generate(
            input={"text": "What keto bread recipes do you have?"},
            retrieveAndGenerateConfiguration={
                "type": "KNOWLEDGE_BASE",
                "knowledgeBaseConfiguration": {
                    "knowledgeBaseId": KB_ID,
                    "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/us.amazon.nova-pro-v1:0",
                },
            },
        )
        output_text = response.get("output", {}).get("text", "")
        assert len(output_text) > 0, "Expected non-empty generated response"

    def test_no_results_query(self, bedrock_agent_runtime):
        """Query for something unlikely to be in the KB."""
        response = bedrock_agent_runtime.retrieve(
            knowledgeBaseId=KB_ID,
            retrievalQuery={"text": "quantum physics lecture notes"},
            retrievalConfiguration={"vectorSearchConfiguration": {"numberOfResults": 3}},
        )
        results = response.get("retrievalResults", [])
        # May still return results (semantic similarity) but scores should be low
        if results:
            # Check that relevance scores are relatively low
            for result in results:
                score = result.get("score", 1.0)
                assert score < 0.8, f"Unexpected high relevance score {score} for unrelated query"
