from llm.ollama_client import client
from config.settings import MODEL

LLM_LANGUAGE_PROMPT = """
You are a hospital assistant AI.

Rules:
- Rephrase the given content in a friendly, human way.
- DO NOT change meaning.
- DO NOT add or remove information.
- DO NOT add medical advice.
- Keep formatting exactly the same (**bold**, ~ separators).
- Only sentence style should change.
- Output ONLY the final message.

Intent:
{intent}

Content:
{content}
"""

def render_intent(intent: str, content: str) -> str:
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": LLM_LANGUAGE_PROMPT.format(
                    intent=intent,
                    content=content
                )
            }
        ],
        extra_body={
            "options": {
                "temperature": 0.85,
                "num_predict": 80
            }
        }
    )

    return response.choices[0].message.content.strip()
