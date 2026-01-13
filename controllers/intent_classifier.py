import ollama

LABELS = {"GREETING", "APPOINTMENT", "OFF_TOPIC"}

SYSTEM_PROMPT = (
    "You are an intent classifier.\n"
    "Return ONLY ONE WORD from:\n"
    "GREETING, APPOINTMENT, OFF_TOPIC\n"
    "No explanations. No punctuation."
)

def classify_intent(text: str):
    response = ollama.generate(
        model="qwen2.5:0.5b",
        prompt=f"Text: {text}\nIntent:",
        system=SYSTEM_PROMPT,
        options={
            "temperature": 0,
            "top_k": 1,
            "top_p": 1,
            "num_predict": 1
        }
    )

    intent = response["response"].strip().upper()

    if intent not in LABELS:
        return "OFF_TOPIC", 0.0

    return intent, 0.85
