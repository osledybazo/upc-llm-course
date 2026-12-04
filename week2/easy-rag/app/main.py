"""
EASY-RAG — EASY-ASSISTANT (Week 2, Exercise 1) grown into a real RAG application.

An assistant = name + system prompt + prompt template ({context}, {user_input})
+ RAG settings + MANY documents, stored in its own collection.

  INGESTION (on upload)                       RETRIEVAL (every chat turn)
  file -> markitdown -> markdown              user message = the query
       -> original + .md under /static/docs   -> query(collection, top_k)
       -> chunk (auto | sections | chars)     -> keep the hits >= threshold
       -> insert(collection, chunk, metadata)  -> none kept? refuse, no LLM call
                                              -> format with provenance -> {context}
                                              -> [system] + bare history + filled template -> LLM

The collection is reached ONLY through the course's collections-manager
(create_collection / insert / query). This file never imports chromadb.

Like Exercise 1, the chat endpoint is stateless: the browser keeps the bare
conversation; only the newest user message is augmented, with fresh chunks.
Assistants are stored in a JSON file (data/assistants.json).
"""
import json
import os
import re
import shutil
import threading
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Literal

from collections_manager import Collection, create_collection, insert, query
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from markitdown import MarkItDown
from openai import AsyncOpenAI, OpenAI, OpenAIError
from pydantic import BaseModel, Field, field_validator, model_validator

from .chunking import STRATEGIES, chunk

load_dotenv()

# ---------- configuration (.env) ----------

# The chat model: writes the answers.
BASE_URL = os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1")
API_KEY = os.environ.get("LLM_API_KEY", "ollama")
MODEL = os.environ.get("LLM_MODEL", "qwen3:1.7b")
TEMPERATURE = float(os.environ.get("LLM_TEMPERATURE", "0.2"))

# The embeddings model: turns chunks and questions into vectors. Can differ from the chat
# endpoint (e.g. answers from a frontier model, embeddings from local Ollama).
EMBED_BASE_URL = os.environ.get("EMBED_BASE_URL", "http://localhost:11434/v1")
EMBED_API_KEY = os.environ.get("EMBED_API_KEY", "ollama")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "nomic-embed-text")

# Defaults for NEW assistants; every assistant can change its own in the UI.
DEFAULT_RAG = {
    "strategy": os.environ.get("CHUNK_STRATEGY", "auto"),
    "chunk_size": int(os.environ.get("CHUNK_SIZE", "350")),
    "chunk_overlap": int(os.environ.get("CHUNK_OVERLAP", "50")),
    "heading_level": int(os.environ.get("HEADING_LEVEL", "2")),
    "top_k": int(os.environ.get("TOP_K", "4")),
    "threshold": float(os.environ.get("THRESHOLD", "0.52")),
}
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", str(20_000_000)))
ALLOWED_EXT = {".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm", ".md", ".markdown", ".txt", ".csv", ".json"}

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data"))
STORE = DATA_DIR / "assistants.json"
DOCS_DIR = DATA_DIR / "docs"                # originals + markdown, served at /static/docs/<assistant>/
COLL_DIR = DATA_DIR / "collections"         # one persisted collection per assistant
DOCS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_SYSTEM_PROMPT = ("You are a helpful assistant. Answer briefly, in Markdown, "
                         "and only with facts from the context.")
DEFAULT_TEMPLATE = """Use only the information in the context below to answer the question.
If the answer is not in the context, say that you do not know.

Context:
----
{context}
----

Question: {user_input}"""

client = AsyncOpenAI(base_url=BASE_URL, api_key=API_KEY)
embed_client = OpenAI(base_url=EMBED_BASE_URL, api_key=EMBED_API_KEY)
app = FastAPI(title="EASY-RAG")


# ---------- storage: one JSON file ----------

_lock = threading.Lock()


def load_all() -> dict[str, dict]:
    if not STORE.exists():
        return {}
    return json.loads(STORE.read_text(encoding="utf-8"))


def save_all(assistants: dict[str, dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(assistants, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STORE)  # atomic: a crash never leaves a half-written file


def get_or_404(assistant_id: str) -> dict:
    a = load_all().get(assistant_id)
    if a is None:
        raise HTTPException(404, "Assistant not found")
    return a


def summary(a: dict) -> dict:
    docs = a.get("documents", [])
    return {**a, "chunk_count": sum(d["inserted"] for d in docs)}


# ---------- the collection: only through collections-manager ----------

def embed(texts: list[str]) -> list[list[float]]:
    """The embedding function handed to the collection (same model for chunks and queries)."""
    resp = embed_client.embeddings.create(model=EMBED_MODEL, input=texts)
    return [row.embedding for row in resp.data]


_collections: dict[str, Collection] = {}


def collection_for(assistant_id: str) -> Collection:
    """One collection per assistant, persisted on disk in its own folder."""
    if assistant_id not in _collections:
        _collections[assistant_id] = create_collection(
            f"assistant-{assistant_id}", embedding_function=embed, metric="cosine",
            description=f"EASY-RAG assistant {assistant_id}", persist_path=str(COLL_DIR / assistant_id))
    return _collections[assistant_id]


# ---------- assistants API ----------

class RagSettings(BaseModel):
    strategy: Literal[STRATEGIES] = DEFAULT_RAG["strategy"]          # type: ignore[valid-type]
    chunk_size: int = Field(DEFAULT_RAG["chunk_size"], ge=100, le=8000)
    chunk_overlap: int = Field(DEFAULT_RAG["chunk_overlap"], ge=0, le=4000)
    heading_level: int = Field(DEFAULT_RAG["heading_level"], ge=1, le=6)
    top_k: int = Field(DEFAULT_RAG["top_k"], ge=1, le=20)
    threshold: float = Field(DEFAULT_RAG["threshold"], ge=0.0, le=1.0)

    @model_validator(mode="after")
    def overlap_smaller_than_size(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk overlap must be smaller than chunk size")
        return self


class AssistantIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    system_prompt: str = ""
    prompt_template: str = DEFAULT_TEMPLATE
    rag: RagSettings = Field(default_factory=RagSettings)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be empty")
        return v

    @field_validator("prompt_template")
    @classmethod
    def has_both_gaps(cls, v: str) -> str:
        missing = [g for g in ("{context}", "{user_input}") if g not in v]
        if missing:
            raise ValueError(f"prompt template must contain {' and '.join(missing)}")
        return v


@app.get("/api/config")
async def config():
    # Never expose keys — only what the UI needs.
    return {
        "model": MODEL,
        "embed_model": EMBED_MODEL,
        "default_system_prompt": DEFAULT_SYSTEM_PROMPT,
        "default_template": DEFAULT_TEMPLATE,
        "default_rag": RagSettings().model_dump(),
        "strategies": list(STRATEGIES),
        "allowed_extensions": sorted(ALLOWED_EXT),
    }


@app.get("/api/assistants")
async def list_assistants():
    return [summary(a) for a in sorted(load_all().values(), key=lambda a: a["created_at"])]


@app.post("/api/assistants", status_code=201)
async def create_assistant(body: AssistantIn):
    a = {"id": uuid.uuid4().hex[:12], **body.model_dump(), "documents": [], "created_at": time.time()}
    with _lock:
        all_ = load_all()
        all_[a["id"]] = a
        save_all(all_)
    return summary(a)


@app.get("/api/assistants/{assistant_id}")
async def get_assistant(assistant_id: str):
    return summary(get_or_404(assistant_id))


@app.put("/api/assistants/{assistant_id}")
async def update_assistant(assistant_id: str, body: AssistantIn):
    """Name, prompts and RAG settings. K and threshold apply from the next turn;
    chunking settings apply to documents uploaded from now on."""
    with _lock:
        all_ = load_all()
        if assistant_id not in all_:
            raise HTTPException(404, "Assistant not found")
        all_[assistant_id].update(body.model_dump())
        save_all(all_)
        return summary(all_[assistant_id])


@app.delete("/api/assistants/{assistant_id}", status_code=204)
def delete_assistant(assistant_id: str):
    """Deletes the assistant, its documents and its collection (its folder on disk)."""
    with _lock:
        all_ = load_all()
        if all_.pop(assistant_id, None) is None:
            raise HTTPException(404, "Assistant not found")
        save_all(all_)
    _collections.pop(assistant_id, None)
    shutil.rmtree(COLL_DIR / assistant_id, ignore_errors=True)
    shutil.rmtree(DOCS_DIR / assistant_id, ignore_errors=True)


# ---------- ingestion ----------

def safe_stem(filename: str) -> str:
    """A filename stem that is safe on disk, in a URL and in a chunk id ("<source>::<n>")."""
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(filename).stem).strip("-._")
    return stem[:60] or "document"


def guess_title(result_title: str | None, markdown: str, fallback: str) -> str:
    if result_title and result_title.strip():
        return result_title.strip()
    m = re.search(r"^#\s+(.+)$", markdown, flags=re.MULTILINE)
    if m:
        return m.group(1).strip()
    first = next((line.strip() for line in markdown.splitlines() if line.strip()), "")
    return first if len(first) <= 100 else fallback   # a short first line is usually the title


@app.post("/api/assistants/{assistant_id}/documents", status_code=201)
def upload_document(assistant_id: str, file: UploadFile = File(...)):
    """Ingest one document into the assistant's collection.

    1 convert to markdown (markitdown) · 2 store original + markdown under /static/docs
    3 chunk with the assistant's settings · 4 insert every chunk with its metadata.
    A plain `def` endpoint: FastAPI runs it in a worker thread, so the (blocking)
    conversion and embedding calls don't freeze the server.
    """
    a = get_or_404(assistant_id)
    rag = a["rag"]
    filename = Path(file.filename or "document.txt").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(415, f"Unsupported file type {ext or '(none)'}; allowed: {', '.join(sorted(ALLOWED_EXT))}")
    raw = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File too large (max {MAX_UPLOAD_BYTES:,} bytes)")
    if not raw.strip():
        raise HTTPException(400, "The file is empty")

    source = safe_stem(filename)
    if any(d["id"] == source for d in a["documents"]):
        raise HTTPException(409, f"{filename!r} is already in this assistant")

    # 2 (first half) — keep the original where it can be linked
    folder = DOCS_DIR / assistant_id
    folder.mkdir(parents=True, exist_ok=True)
    original = folder / f"{source}{ext}"
    md_file = folder / (f"{source}.md" if ext not in (".md", ".markdown") else f"{source}.distilled.md")
    original.write_bytes(raw)

    def cleanup():
        original.unlink(missing_ok=True)
        md_file.unlink(missing_ok=True)

    # 1 — convert to markdown
    try:
        result = MarkItDown().convert(str(original))
    except Exception as e:
        cleanup()
        raise HTTPException(422, f"Could not convert {filename!r} to markdown: {e}") from e
    markdown = (result.text_content or "").strip()
    if not markdown:
        cleanup()
        raise HTTPException(422, f"No text found in {filename!r} (a scanned PDF needs OCR first)")
    md_file.write_text(markdown, encoding="utf-8")   # 2 (second half) — the markdown distillation
    title = guess_title(result.title, markdown, Path(filename).stem)
    doc_url = f"/static/docs/{assistant_id}/{original.name}"
    md_url = f"/static/docs/{assistant_id}/{md_file.name}"

    # 3 — chunk
    chunks, strategy_label = chunk(markdown, rag["strategy"], rag["chunk_size"], rag["chunk_overlap"],
                                   rag["heading_level"])

    # 4 — insert, through the collections manager
    col = collection_for(assistant_id)
    ingested_at = date.today().isoformat()
    inserted, errors = 0, []
    for n, text in enumerate(chunks):
        r = insert(col, text, {
            "source": source, "filename": filename, "title": title,
            "doc_url": doc_url, "md_url": md_url, "chunk_number": n,
            "chunking_strategy": strategy_label, "ingested_at": ingested_at,
        })
        inserted += r["ok"]
        if not r["ok"]:
            errors.append(f"chunk {n}: {r['error']}")
    if inserted == 0:
        cleanup()
        raise HTTPException(502, f"No chunk could be inserted (is the embeddings model up?): {errors[:1]}")

    doc = {
        "id": source, "filename": filename, "title": title, "doc_url": doc_url, "md_url": md_url,
        "markdown_chars": len(markdown), "chunks": len(chunks), "inserted": inserted,
        "chunking_strategy": strategy_label, "ingested_at": ingested_at,
    }
    with _lock:
        all_ = load_all()
        if assistant_id not in all_:
            raise HTTPException(404, "Assistant was deleted during the upload")
        all_[assistant_id]["documents"].append(doc)
        save_all(all_)
        return {"assistant": summary(all_[assistant_id]), "document": doc, "errors": errors}


# ---------- retrieval + chat ----------

class ChatRequest(BaseModel):
    # BARE conversation as the user sees it; the last item is the new user message.
    messages: list[dict[str, Any]]


def retrieve(a: dict, question: str) -> dict:
    """The user's message IS the query. Ask for top-K WITHOUT the threshold, then split,
    so the UI can also show what the gate dropped."""
    rag = a["rag"]
    hits = query(collection_for(a["id"]), question, top_k=rag["top_k"])
    rows = [{
        "source": h["metadata"]["source"], "title": h["metadata"].get("title"),
        "filename": h["metadata"].get("filename"), "doc_url": h["metadata"].get("doc_url"),
        "md_url": h["metadata"].get("md_url"), "chunk_number": h["metadata"].get("chunk_number"),
        "chunking_strategy": h["metadata"].get("chunking_strategy"),
        "similarity": h["similarity"], "chunk": h["chunk"],
    } for h in hits]
    return {
        "top_k": rag["top_k"], "threshold": rag["threshold"],
        "kept": [r for r in rows if r["similarity"] >= rag["threshold"]],
        "dropped": [r for r in rows if r["similarity"] < rag["threshold"]],
    }


def format_context(kept: list[dict]) -> str:
    """The retrieved chunks as markdown, each with its provenance (like simple-dynamic-rag)."""
    return "\n\n".join(
        f"[{h['title']} · chunk {h['chunk_number']} · {h['doc_url']} · similarity {h['similarity']:.3f}]\n{h['chunk']}"
        for h in kept)


def refusal_text(retrieval: dict) -> str:
    best = max((h["similarity"] for h in retrieval["dropped"]), default=None)
    why = (f"the best match scores {best:.2f}, below this assistant's threshold of {retrieval['threshold']:.2f}"
           if best is not None else "nothing was retrieved")
    return ("I don't know. None of this assistant's documents has a passage relevant enough "
            f"to answer that ({why}), so I'm not going to guess.")


GAP = re.compile(r"\{(context|user_input)\}")


def fill_template(template: str, context: str, user_input: str) -> list[dict[str, str]]:
    """Fill the two gaps; returns labelled parts so the UI can highlight them.
    "".join(p["text"] for p in parts) is the exact string sent to the model.
    One pass over the TEMPLATE only (same as Exercise 1): chunks may contain { },
    and a user typing "{context}" must not get it expanded."""
    values = {"context": context, "user_input": user_input}
    parts, pos = [], 0
    for m in GAP.finditer(template):
        if m.start() > pos:
            parts.append({"kind": "template", "text": template[pos:m.start()]})
        parts.append({"kind": m.group(1), "text": values[m.group(1)]})
        pos = m.end()
    if pos < len(template):
        parts.append({"kind": "template", "text": template[pos:]})
    return parts


async def prepare(assistant_id: str, req: ChatRequest) -> tuple[dict, str, dict]:
    a = get_or_404(assistant_id)
    msgs = req.messages
    if not msgs or msgs[-1].get("role") != "user" or not isinstance(msgs[-1].get("content"), str):
        raise HTTPException(400, "The last message must be a user message with text content")
    if not a.get("documents"):
        raise HTTPException(400, "Upload at least one document to this assistant before chatting")
    question = msgs[-1]["content"]
    try:
        retrieval = await run_in_threadpool(retrieve, a, question)   # embedding call is blocking
    except OpenAIError as e:
        raise HTTPException(502, f"Embedding the question failed: {e}") from e
    return a, question, retrieval


def build_payload(a: dict, req: ChatRequest, question: str, kept: list[dict], stream: bool):
    parts = fill_template(a["prompt_template"], format_context(kept), question)
    messages: list[dict[str, Any]] = []
    if a.get("system_prompt"):
        messages.append({"role": "system", "content": a["system_prompt"]})
    messages += [{"role": m["role"], "content": m["content"]} for m in req.messages[:-1]]  # history stays bare
    messages.append({"role": "user", "content": "".join(p["text"] for p in parts)})
    payload: dict[str, Any] = {"model": MODEL, "messages": messages, "temperature": TEMPERATURE}
    if stream:
        payload["stream"] = True
        payload["stream_options"] = {"include_usage": True}  # final chunk carries token usage
    return payload, parts


@app.post("/api/assistants/{assistant_id}/chat")
async def chat(assistant_id: str, req: ChatRequest):
    """Baseline: wait for the whole answer, return it in one JSON blob."""
    a, question, retrieval = await prepare(assistant_id, req)
    if not retrieval["kept"]:
        return {"content": refusal_text(retrieval), "refused": True, "retrieval": retrieval,
                "usage": None, "reasoning": None, "filled_parts": None, "request": None}
    payload, parts = build_payload(a, req, question, retrieval["kept"], stream=False)
    try:
        resp = await client.chat.completions.create(**payload)
    except OpenAIError as e:
        raise HTTPException(502, f"LLM call failed: {e}") from e
    msg = resp.choices[0].message
    return {
        "content": msg.content or "",
        "refused": False,
        "retrieval": retrieval,
        "reasoning": (msg.model_extra or {}).get("reasoning"),  # e.g. qwen3 thinking, via Ollama
        "finish_reason": resp.choices[0].finish_reason,
        "usage": resp.usage.model_dump() if resp.usage else None,
        "filled_parts": parts,
        "request": payload,
    }


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.post("/api/assistants/{assistant_id}/chat/stream")
async def chat_stream(assistant_id: str, req: ChatRequest):
    """SSE: `retrieval`, then either a refusal (`delta` + `done` with refused=true, no LLM
    call) or `request`, any number of `reasoning`/`delta`, and `done` (with usage)."""
    a, question, retrieval = await prepare(assistant_id, req)

    async def relay():
        yield sse("retrieval", retrieval)
        if not retrieval["kept"]:
            yield sse("delta", {"content": refusal_text(retrieval)})
            yield sse("done", {"usage": None, "finish_reason": "refused", "refused": True})
            return
        payload, parts = build_payload(a, req, question, retrieval["kept"], stream=True)
        yield sse("request", {"request": payload, "filled_parts": parts})
        usage = finish_reason = None
        try:
            stream = await client.chat.completions.create(**payload)
            async for chunk_ in stream:
                if chunk_.usage:
                    usage = chunk_.usage.model_dump()
                if not chunk_.choices:
                    continue
                choice = chunk_.choices[0]
                if choice.delta:
                    reasoning = (choice.delta.model_extra or {}).get("reasoning")
                    if reasoning:
                        yield sse("reasoning", {"content": reasoning})
                    if choice.delta.content:
                        yield sse("delta", {"content": choice.delta.content})
                if choice.finish_reason:
                    finish_reason = choice.finish_reason
        except OpenAIError as e:
            yield sse("error", {"detail": f"LLM call failed: {e}"})
            return
        yield sse("done", {"usage": usage, "finish_reason": finish_reason, "refused": False})

    return StreamingResponse(relay(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- static files ----------

class DocumentFiles(StaticFiles):
    """Serves the uploaded originals and their markdown. Uploads are untrusted: HTML/SVG
    are sandboxed (no scripts on our origin), markdown is shown as plain text."""

    def file_response(self, full_path, *args, **kwargs):
        resp = super().file_response(full_path, *args, **kwargs)
        suffix = Path(str(full_path)).suffix.lower()
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if suffix == ".md":
            resp.headers["content-type"] = "text/plain; charset=utf-8"
        if suffix != ".pdf":  # the browser's PDF viewer does not run inside a CSP sandbox
            resp.headers["Content-Security-Policy"] = "sandbox"
        return resp


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static/docs", DocumentFiles(directory=DOCS_DIR), name="docs")   # before /static: first match wins
app.mount("/static", StaticFiles(directory=STATIC), name="static")
