"""
llm_adapter.py — Swappable LLM Call
Default: Groq (free tier, Llama 3.3 70B)
Alternatives: Gemini, Claude, OpenAI — uncomment the relevant section

SETUP (Groq default):
  1. Get a free API key at https://console.groq.com/keys
  2. Set environment variable:
       export GROQ_API_KEY="your-key-here"   (Mac/Linux)
       set GROQ_API_KEY=your-key-here        (Windows CMD)
     (or place GROQ_API_KEY=... in a .env file at the repo root)
  3. Install:
       pip3 install groq

ALTERNATIVE — Gemini:
  export GEMINI_API_KEY="your-key-here"
  pip3 install google-generativeai
  Uncomment the Gemini section below and comment out the Groq section.

ALTERNATIVE — Claude / OpenAI: see the commented sections further down.
"""

import os


def _load_dotenv():
    """Minimal .env loader so GROQ_API_KEY can live in a git-ignored .env file.
    Searches this dir and parent dirs. No external dependency."""
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (here, os.path.dirname(here), os.path.dirname(os.path.dirname(here))):
        path = os.path.join(d, ".env")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, val = line.partition("=")
                    os.environ.setdefault(key.strip(), val.strip())
            return


_load_dotenv()


# ══════════════════════════════════════════════════════════════════════
# GROQ (DEFAULT)
# ══════════════════════════════════════════════════════════════════════
def call_llm(prompt: str) -> str:
    """
    Call Groq (Llama 3.3 70B) with the given prompt.
    Returns the text response as a string.
    """
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return (
            "[LLM NOT CONFIGURED] Set GROQ_API_KEY environment variable.\n"
            "Get a free key at https://console.groq.com/keys\n\n"
            "Prompt that would have been sent:\n" + prompt[:500] + "..."
        )
    try:
        from groq import Groq
        client = Groq(api_key=api_key)
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content
    except ImportError:
        return "[ERROR] groq not installed. Run: pip3 install groq"
    except Exception as e:
        return f"[LLM ERROR] {str(e)}"


# ══════════════════════════════════════════════════════════════════════
# GEMINI (ALTERNATIVE — uncomment to use)
# ══════════════════════════════════════════════════════════════════════
# def call_llm(prompt: str) -> str:
#     api_key = os.environ.get("GEMINI_API_KEY")
#     if not api_key:
#         return "[LLM NOT CONFIGURED] Set GEMINI_API_KEY environment variable."
#     try:
#         import google.generativeai as genai
#         genai.configure(api_key=api_key)
#         model = genai.GenerativeModel("gemini-1.5-flash")
#         response = model.generate_content(prompt)
#         return response.text
#     except ImportError:
#         return "[ERROR] google-generativeai not installed. Run: pip3 install google-generativeai"
#     except Exception as e:
#         return f"[LLM ERROR] {str(e)}"


# ══════════════════════════════════════════════════════════════════════
# CLAUDE (ALTERNATIVE — uncomment to use)
# ══════════════════════════════════════════════════════════════════════
# def call_llm(prompt: str) -> str:
#     api_key = os.environ.get("ANTHROPIC_API_KEY")
#     if not api_key:
#         return "[LLM NOT CONFIGURED] Set ANTHROPIC_API_KEY environment variable."
#     try:
#         import anthropic
#         client = anthropic.Anthropic(api_key=api_key)
#         message = client.messages.create(
#             model="claude-3-haiku-20240307",
#             max_tokens=1024,
#             messages=[{"role": "user", "content": prompt}]
#         )
#         return message.content[0].text
#     except ImportError:
#         return "[ERROR] anthropic not installed. Run: pip3 install anthropic"
#     except Exception as e:
#         return f"[LLM ERROR] {str(e)}"


# ══════════════════════════════════════════════════════════════════════
# OPENAI (ALTERNATIVE — uncomment to use)
# ══════════════════════════════════════════════════════════════════════
# def call_llm(prompt: str) -> str:
#     api_key = os.environ.get("OPENAI_API_KEY")
#     if not api_key:
#         return "[LLM NOT CONFIGURED] Set OPENAI_API_KEY environment variable."
#     try:
#         from openai import OpenAI
#         client = OpenAI(api_key=api_key)
#         response = client.chat.completions.create(
#             model="gpt-4o-mini",
#             messages=[{"role": "user", "content": prompt}]
#         )
#         return response.choices[0].message.content
#     except ImportError:
#         return "[ERROR] openai not installed. Run: pip3 install openai"
#     except Exception as e:
#         return f"[LLM ERROR] {str(e)}"


# ══════════════════════════════════════════════════════════════════════
# TEST
# ══════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("Testing LLM adapter...")
    result = call_llm("Say 'LLM adapter working' and nothing else.")
    print(f"Response: {result}")
