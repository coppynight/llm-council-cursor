"""Configuration for the LLM Council.

This build uses the local `cursor-agent` CLI as the model backend, so no
OpenRouter / OpenAI API key is required. You only need:

    1. Cursor CLI installed and on PATH (`which cursor-agent`)
    2. Logged in via `cursor-agent login`

Model IDs come from `cursor-agent --list-models`.
"""

# Council members - run in parallel for Stage 1 and Stage 2.
# Picked across vendors so peer review actually sees different perspectives.
COUNCIL_MODELS = [
    "gpt-5.5-medium",            # OpenAI GPT-5.5
    "claude-4.6-sonnet-medium",  # Anthropic Claude Sonnet 4.6
    "composer-2.5",              # Cursor Composer 2.5
]

# Chairman model - synthesizes the final answer in Stage 3.
CHAIRMAN_MODEL = "gpt-5.5-medium"

# Title model - generates a short conversation title from the first message.
# Should be fast and cheap; correctness barely matters.
TITLE_MODEL = "composer-2.5-fast"

# Data directory for conversation storage.
DATA_DIR = "data/conversations"
