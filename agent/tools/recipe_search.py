import logging
import os

import boto3
from strands import tool

logger = logging.getLogger(__name__)

_region = os.environ.get("AWS_REGION", "us-east-1")

bedrock_agent_runtime = boto3.client(
    "bedrock-agent-runtime",
    region_name=_region,
)

KB_ID = os.environ.get("BEDROCK_KB_ID", "")


@tool
def search_recipes(query: str) -> str:
    """Search the recipe knowledge base for recipes matching the query.

    Use this tool whenever a user asks about recipes, ingredients, cooking methods,
    or nutrition information. The knowledge base contains a personal recipe collection.

    Returns the matching recipe texts so you can read them and respond to the user.

    Args:
        query: Natural language search query about recipes
    """
    if not KB_ID:
        return "Error: Knowledge Base ID not configured. Set BEDROCK_KB_ID environment variable."

    try:
        response = bedrock_agent_runtime.retrieve(
            knowledgeBaseId=KB_ID,
            retrievalQuery={"text": query},
            retrievalConfiguration={
                "vectorSearchConfiguration": {
                    "numberOfResults": 3,
                }
            },
        )

        results = response.get("retrievalResults", [])
        if not results:
            return "No recipes found matching that query."

        # Group chunks by source file so multi-chunk recipes are reassembled
        source_chunks = {}
        for r in results:
            score = r.get("score", 0)
            if score < 0.3:
                continue

            text = r.get("content", {}).get("text", "").strip()
            if not text:
                continue

            source = r.get("location", {}).get("s3Location", {}).get("uri", "")
            source_name = source.split("/")[-1].replace(".md", "") if source else "unknown"

            if source not in source_chunks:
                source_chunks[source] = {"name": source_name, "score": score, "texts": []}
            source_chunks[source]["texts"].append(text)
            # Keep the highest score for this source
            if score > source_chunks[source]["score"]:
                source_chunks[source]["score"] = score

        if not source_chunks:
            return "No recipes found with a strong enough match. Try a different search."

        chunks = []
        for entry in source_chunks.values():
            merged = "\n\n".join(entry["texts"])
            chunks.append(f"--- Recipe: {entry['name']} (score: {entry['score']:.2f}) ---\n{merged}")

        return f"Found {len(source_chunks)} recipe(s):\n\n" + "\n\n".join(chunks)

    except Exception as e:
        logger.exception("Error searching recipe knowledge base")
        return f"Error searching recipes: {str(e)}"
