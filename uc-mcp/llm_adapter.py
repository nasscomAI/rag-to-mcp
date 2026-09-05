"""
llm_adapter.py — Swappable LLM Call
Default: Google Gemini via google-genai (free tier)
Loads GEMINI_API_KEY from .env in project root when not set in the environment.

SETUP:
  1. Get a free API key at https://aistudio.google.com/app/apikey
  2. Add to rag-to-mcp/.env or nasscom/.env:
       GEMINI_API_KEY=your-key-here
  3. Install: pip install google-genai
"""

import os
import time
from pathlib import Path

_MODEL = "gemini-3.5-flash-lite"


def _load_env() -> None:
    """Load GEMINI_API_KEY from .env files if not already set."""
    if os.environ.get("GEMINI_API_KEY"):
        return

    candidates = [
        Path(__file__).resolve().parents[1] / ".env",  # rag-to-mcp/.env
        Path(__file__).resolve().parents[2] / ".env",  # nasscom/.env
    ]
    for env_path in candidates:
        if not env_path.is_file():
            continue
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip("'\"")
            if key and key not in os.environ:
                os.environ[key] = value
        if os.environ.get("GEMINI_API_KEY"):
            return


def call_llm(prompt: str) -> str:
    """Call Gemini with the given prompt. Returns the text response."""
    _load_env()
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return (
            "[LLM NOT CONFIGURED] Set GEMINI_API_KEY in .env or the environment.\n"
            "Get a free key at https://aistudio.google.com/app/apikey\n\n"
            "Prompt that would have been sent:\n" + prompt[:500] + "..."
        )

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        config = types.GenerateContentConfig(
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                disable=True
            )
        )
        last_error = None
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=_MODEL,
                    contents=prompt,
                    config=config,
                )
                time.sleep(0.5)
                return response.text.strip()
            except Exception as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep(2 ** attempt)
        return f"[LLM ERROR] {last_error}"
    except ImportError:
        return "[ERROR] google-genai not installed. Run: pip install google-genai"
    except Exception as e:
        return f"[LLM ERROR] {str(e)}"


if __name__ == "__main__":
    print("Testing LLM adapter...")
    result = call_llm("Say 'LLM adapter working' and nothing else.")
    print(f"Response: {result}")
