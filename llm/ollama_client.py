from openai import OpenAI
from config.settings import API_KEY, OLLAMA_BASE_URL

client = OpenAI(
    base_url=OLLAMA_BASE_URL,
    api_key=API_KEY
)
