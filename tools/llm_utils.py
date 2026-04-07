import time
import os


# ─── Centralized Model Config ────────────────────────────
# Pool of models to cycle through if rate-limits or regional errors occur
MODEL_POOL = [
    "gemini-2.0-flash",
    "gemini-1.5-flash",
    "gemini-1.5-pro",
    "gemini-1.5-flash-8b"
]

MODEL_STATE = {
    "current_index": 0
}

def get_active_model() -> str:
    idx = MODEL_STATE["current_index"]
    return MODEL_POOL[idx]

def trigger_model_fallback():
    if MODEL_STATE["current_index"] < len(MODEL_POOL) - 1:
        MODEL_STATE["current_index"] += 1
        new_model = get_active_model()
        print(f"   🔄 [System] Scaling error/limit hit. Hot-swapping to {new_model}...")
    else:
        print("   ⚠️ [System] All fallback models exhausted.")


def get_api_key():
    """Get the Google API key from environment."""
    key = os.getenv("GOOGLE_API_KEY")
    if not key:
        raise ValueError("GOOGLE_API_KEY environment variable is not set!")
    return key


def safe_llm_call(func, max_retries=6):
    """
    Wraps an LLM call with exponential backoff retry logic and automatic model swapping.
    Handles 429 (rate limit), 503 (service unavailable), and timeout errors.
    """
    delays = [5, 10, 20, 30, 45, 60]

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
                # If we fail 3 times on the primary model, swap to backup
                if attempt == 2 and "429" in error_msg:
                    trigger_model_fallback()
                    
                delay = delays[min(attempt, len(delays) - 1)]
                print(f"  ⚠️ Retryable error on {get_active_model()} (attempt {attempt+1}/{max_retries}), "
                      f"retrying in {delay}s: {str(e)[:120]}")
                time.sleep(delay)
            else:
                raise e

    raise Exception(f"❌ Failed after all retries on {get_active_model()}")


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
