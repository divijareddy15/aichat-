from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Optional
import os
from dotenv import load_dotenv
from groq import Groq

from database import get_db, init_db, Thread, Message, GlobalMemory

load_dotenv()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

init_db()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))


class ThreadCreate(BaseModel):
    title: Optional[str] = "New Chat"

class ThreadOut(BaseModel):
    id: int
    title: str
    class Config:
        from_attributes = True

class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    class Config:
        from_attributes = True

class ChatRequest(BaseModel):
    thread_id: int
    user_message: str


def _update_global_memory(db: Session, thread_title: str, user_msg: str, ai_reply: str):
    mem = db.query(GlobalMemory).first()
    existing = mem.summary or ""

    merge_prompt = f"""You are a memory manager. You maintain a permanent, concise summary of everything a user has ever discussed across all their chat threads.

EXISTING MEMORY:
{existing if existing else "(empty — this is the first ever conversation)"}

NEW EXCHANGE (from thread: "{thread_title}"):
User: {user_msg}
Assistant: {ai_reply}

Your job:
- Merge the new exchange into the existing memory.
- Keep ALL important facts, preferences, decisions, names, topics ever mentioned.
- Be concise but NEVER drop old information.
- Write in third-person, e.g. "The user mentioned...", "The user prefers..."
- Do NOT add any preamble. Output ONLY the updated memory text."""

    response = client.chat.completions.create(
        model="llama3-8b-8192",
        messages=[{"role": "user", "content": merge_prompt}],
        max_tokens=1500,
    )
    updated_summary = response.choices[0].message.content.strip()

    mem.summary = updated_summary
    from datetime import datetime
    mem.updated_at = datetime.utcnow()
    db.commit()


@app.get("/threads", response_model=List[ThreadOut])
def list_threads(db: Session = Depends(get_db)):
    return db.query(Thread).order_by(Thread.created_at.desc()).all()


@app.post("/threads", response_model=ThreadOut)
def create_thread(body: ThreadCreate, db: Session = Depends(get_db)):
    thread = Thread(title=body.title)
    db.add(thread)
    db.commit()
    db.refresh(thread)
    return thread


@app.delete("/threads/{thread_id}")
def delete_thread(thread_id: int, db: Session = Depends(get_db)):
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    db.delete(thread)
    db.commit()
    return {"ok": True}


@app.get("/memory")
def get_memory(db: Session = Depends(get_db)):
    mem = db.query(GlobalMemory).first()
    return {"summary": mem.summary if mem else ""}


@app.get("/threads/{thread_id}/messages", response_model=List[MessageOut])
def get_messages(thread_id: int, db: Session = Depends(get_db)):
    thread = db.query(Thread).filter(Thread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    return thread.messages


@app.post("/chat")
def chat(body: ChatRequest, db: Session = Depends(get_db)):
    thread = db.query(Thread).filter(Thread.id == body.thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    mem = db.query(GlobalMemory).first()
    global_summary = mem.summary if mem else ""

    system_prompt = (
        "You are a helpful AI assistant with permanent memory across ALL conversations.\n\n"
    )
    if global_summary:
        system_prompt += (
            "PERMANENT MEMORY — everything you know about this user from all past chats:\n"
            f"{global_summary}\n\n"
            "Use this memory naturally. Reference past context when relevant.\n"
        )

    history = [
        {"role": m.role, "content": m.content}
        for m in thread.messages
    ]
    history.append({"role": "user", "content": body.user_message})

    db.add(Message(thread_id=body.thread_id, role="user", content=body.user_message))
    db.commit()

    response = client.chat.completions.create(
        model="llama3-8b-8192",
        messages=[{"role": "system", "content": system_prompt}] + history,
    )
    ai_reply = response.choices[0].message.content

    db.add(Message(thread_id=body.thread_id, role="assistant", content=ai_reply))

    if thread.title == "New Chat":
        thread.title = body.user_message[:40]

    db.commit()

    _update_global_memory(db, thread.title, body.user_message, ai_reply)

    return {"reply": ai_reply}