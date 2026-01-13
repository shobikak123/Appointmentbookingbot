from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from controllers.chat_controller import chat_bot, reset_session 
from llm.ollama_client import client
from config.settings import MODEL
app = FastAPI()

@app.on_event("startup")
async def warmup_model():
    client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": "hi"}],
        extra_body={"options": {"num_predict": 1}}
    )

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", response_class=HTMLResponse)
async def home():
    with open("templates/index.html", encoding="utf-8") as f:
        return f.read()

@app.post("/chat")
async def chat(request: Request):
    return await chat_bot(request)

@app.post("/reset")
async def reset():
    reset_session()
    return {"status": "ok"}
