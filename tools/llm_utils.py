import time
import os


# ─── Centralized Model Config ────────────────────────────
# Use gemini-2.0-flash for speed on parsing/evaluation tasks
# Use gemini-2.0-flash for complex reasoning (negotiation, scoring justification)
DEFAULT_MODEL = "gemini-2.0-flash"
REASONING_MODEL = "gemini-2.0-flash"


def get_api_key():
    """Get the Google API key from environment."""
    key = os.getenv("GOOGLE_API_KEY")
    if not key:
        raise ValueError("GOOGLE_API_KEY environment variable is not set!")
    return key


def safe_llm_call(func, max_retries=5):
    """
    Wraps an LLM call with exponential backoff retry logic.
    Handles 429 (rate limit), 503 (service unavailable), and timeout errors.
    """
    delays = [5, 10, 20, 30, 60]

    for attempt in range(max_retries):
        try:
            return func()
        except Exception as e:
            error_msg = str(e).lower()

            is_retryable = any(kw in error_msg for kw in [
                "429", "resource_exhausted", "rate limit",
                "503", "service unavailable", "deadline exceeded",
                "timeout", "internal", "500",
            ])

            if is_retryable and attempt < max_retries - 1:
                delay = delays[min(attempt, len(delays) - 1)]
                print(f"  ⚠️ Retryable error (attempt {attempt+1}/{max_retries}), "
                      f"retrying in {delay}s: {str(e)[:120]}")
                time.sleep(delay)
            else:
                raise e

    raise Exception("❌ Failed after all retries")


def extract_content_string(response) -> str:
    """
    Safely extracts a plain text string from a LangChain AI response.
    Handles both string content and list-of-blocks content.
    """
    content_obj = response.content
    if isinstance(content_obj, list):
        parts = []
        for block in content_obj:
            if isinstance(block, dict):
                parts.append(block.get("text", ""))
            else:
                parts.append(str(block))
        return " ".join(parts).strip()
    return str(content_obj).strip()


def clean_json_string(text: str) -> str:
    """Strip markdown code fences from JSON responses."""
    text = text.strip()
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()
