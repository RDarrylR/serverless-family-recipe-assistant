import os

LLM_CONFIGS = {
    "nova": {
        "model_id": "us.amazon.nova-pro-v1:0",
        "description": "Amazon Nova Pro - default, uses AWS credits",
    },
    "nova-lite": {
        "model_id": "us.amazon.nova-lite-v1:0",
        "description": "Amazon Nova Lite - faster, cheaper",
    },
    "claude": {
        "model_id": "us.anthropic.claude-sonnet-4-20250514-v1:0",
        "description": "Claude Sonnet 4 - higher quality",
    },
    "claude-haiku": {
        "model_id": "us.anthropic.claude-3-5-haiku-20241022-v1:0",
        "description": "Claude Haiku 3.5 - fast and cheap",
    },
}

DEFAULT_LLM = "nova"


def get_model_config() -> dict:
    """Return the model configuration for the active LLM.

    Reads the ACTIVE_LLM environment variable to determine which model to use.
    Falls back to DEFAULT_LLM ("nova") if not set.

    Returns:
        dict with "model_id" and "description" keys.

    Raises:
        ValueError: If the ACTIVE_LLM value doesn't match any known configuration.
    """
    active = os.environ.get("ACTIVE_LLM", DEFAULT_LLM)
    if active not in LLM_CONFIGS:
        raise ValueError(
            f"Unknown LLM config '{active}'. Available: {list(LLM_CONFIGS.keys())}"
        )
    return LLM_CONFIGS[active]
