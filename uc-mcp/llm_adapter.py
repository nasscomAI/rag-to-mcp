"""
llm_adapter.py — Swappable LLM Call
Active provider for this submission: Groq (Llama family via Groq's API)
Alternatives: Gemini (repo default), Claude, OpenAI — see the commented
sections below to switch back.

SETUP (Groq — active below):
  1. Get a free API key at https://console.groq.com (API Keys tab)
  2. Set environment variable:
       export GROQ_API_KEY="your-key-here"      (Mac/Linux)
       set GROQ_API_KEY=your-key-here           (Windows CMD)
  3. Install:
       pip3 install groq

  Model note: this file originally pointed the Claude alternative at
  claude-3-haiku-20240307, which is well before the current Claude
  lineup — updated below to claude-haiku-4-5, the current fast/cheap
  tier. The Groq model here (openai/gpt-oss-120b) was verified
  reachable at submission time; run `Groq().models.list()` if it
  drifts, the same way any hosted model catalogue does over time.

ALTERNATIVE — Gemini (repo default):
  export GEMINI_API_KEY="your-key-here"
  pip3 install google-generativeai
  Uncomment the Gemini section below and comment out the Groq section.

ALTERNATIVE — Claude:
  export ANTHROPIC_API_KEY="your-key-here"
  pip3 install anthropic
  Uncomment the Claude section below and comment out the Groq section.

ALTERNATIVE — OpenAI:
  export OPENAI_API_KEY="your-key-here"
  pip3 install openai
  Uncomment the OpenAI section below and comment out the Groq section.
"""

import os

# ══════════════════════════════════════════════════════════════════════
# GROQ (ACTIVE for this submission)
# ══════════════════════════════════════════════════════════════════════
def call_llm(prompt: str) -> str:
    """
    Call Groq's hosted Llama/OSS models with the given prompt.
    Returns the text response as a string.
    """
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return (
            "[LLM NOT CONFIGURED] Set GROQ_API_KEY environment variable.\n"
            "Get a free key at https://console.groq.com\n\n"
            "Prompt that would have been sent:\n" + prompt[:500] + "..."
        )
    try:
        from groq import Groq
        client = Groq(api_key=api_key)
        response = client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=[{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content
    except ImportError:
        return "[ERROR] groq not installed. Run: pip3 install groq"
    except Exception as e:
        return f"[LLM ERROR] {str(e)}"


# ══════════════════════════════════════════════════════════════════════
# GEMINI (REPO DEFAULT — uncomment to use)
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
#             model="claude-haiku-4-5",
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
