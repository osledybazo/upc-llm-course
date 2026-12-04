# Week 2 · Final Project — EASY-RAG

EASY-ASSISTANT ([`week2/exercise1`](../exercise1)) grown into a real RAG application. An
assistant no longer pastes one whole file into every prompt: it has **many documents**,
stored as chunks in **its own collection**, and on every turn it retrieves **only the few
chunks that match the question by meaning**.

```text
INGESTION (upload)                                   RETRIEVAL (every chat turn)

file ─▶ markitdown ─▶ markdown                       user message = the query
          │                                            │
          ├─▶ original + .md  → /static/docs/<id>/      ├─▶ query(collection, top_k=K)
          │                                            ├─▶ keep similarity ≥ threshold
          ├─▶ chunk (auto | sections | chars)          │     none kept? ─▶ "I don't know" (no LLM call)
          │                                            ├─▶ format chunks with provenance ─▶ {context}
          └─▶ insert(collection, chunk, metadata)      └─▶ [system] + bare history + filled template ─▶ LLM
                ▲                                                  │
                └───────── one collection per assistant ◀──────────┘   answer + sources + usage → UI
```

The collection is reached **only** through the course's
[`collections-manager`](https://github.com/granludo/ludo-engsoft/tree/main/week-02/collections-manager)
(`create_collection` / `insert` / `query`); the app never imports ChromaDB. It is a uv
**path dependency**, like the course's `simple-dynamic-rag`.

## Run it

You need the course repository cloned at the **root of this repo** as `ludo-engsoft/`
(`git clone https://github.com/granludo/ludo-engsoft`), because the path dependency points to
`../../ludo-engsoft/week-02/collections-manager`. If yours is elsewhere, change that path
in `pyproject.toml`.

```bash
ollama serve
ollama pull qwen3:1.7b          # writes the answers
ollama pull nomic-embed-text    # turns text into vectors

cd week2/easy-rag
cp .env.example .env            # optional: every value has a working default
uv sync
uv run uvicorn app.main:app --port 6663
```

Open **<http://localhost:6663>**, click **+ New**, give the assistant a name, pick the three
files in [`samples/`](samples) (all fictional, so the model can't know them from training)
and **Save**. Each file is converted, chunked and inserted, and the form reports the counts.
Then try:

| Question | What should happen |
|---|---|
| *How much does the cloud loaf cost?* | 4.80 €, sources: only `nimbus-bakery.txt` |
| *When can beginners go rowing?* | Saturdays, with a coach, sources: only the rowing handbook |
| *How long is the kettle guaranteed for?* | three years, sources: only the kettle PDF |
| *Who won the 2018 football World Cup?* | **refused**: nothing reaches the threshold, the model is not called |

## What the page shows

- **Left:** the assistants. The form has the prompts, the **retrieval** settings (top K, threshold),
  the **chunking** settings (strategy, size, overlap, heading level) and the **documents**, each
  with a link to the original and to its markdown distillation.
- **Centre:** the chat. Under every answer, the **sources**: document title (a link to the
  original under `/static`), chunk number and similarity; click a source to read the chunk.
  The chunks that the threshold dropped are listed too, and so is the token usage. A refusal says
  that the model was not called, and shows the closest chunks with their (too low) similarity.
- **Right, the context view:** the retrieval table (injected / below threshold), tokens per
  turn, the filled-in prompt (retrieved chunks in yellow, question in green) and the full request.

## Settings, and why these defaults

Defaults for new assistants live in `.env` (see `.env.example`); every assistant can change
its own in the UI. **K and threshold** apply from the next question. **Chunking** applies to
documents uploaded afterwards (each chunk records the strategy it was cut with).

- **Chunking: `auto`, size 350, overlap 50, level 2.** `auto` cuts at the document's own `##`
  headings, splits any section longer than 350 characters with a sliding window (repeating the
  heading on each piece), and falls back to the sliding window when there are no headings. That
  last case matters: markitdown turns a PDF into text **without** `##` headings, so plain
  `sections` returns a whole PDF as one chunk. 350 characters gave the best separation between
  answerable and unanswerable questions on the samples (800 and 500 were worse).
- **K = 4.** The answer is usually in the first 1–2 chunks; 4 adds neighbours for context and still
  costs only ~350 tokens of context per turn.
- **Threshold = 0.52** (cosine). Calibrated with `scripts/calibrate.py`: on `nomic-embed-text`
  unrelated questions still score ~0.43–0.51, while answerable ones score ≥ 0.54. Near-topic
  questions (*"how do I learn to swim?"* against a rowing handbook, 0.57; *"which train goes to
  Barcelona airport?"* against documents set in Vilanova, 0.53) pass the gate anyway: no single
  threshold separates them from real questions.
  For those the grounded template ("If the answer is not in the context, say that you do not
  know") is the second line of defence, and qwen3 does say it does not know.

To calibrate for other documents, edit the question lists in `scripts/calibrate.py` and run
`uv run python -m scripts.calibrate <assistant_id>` (retrieval only, no LLM calls).

## Design notes

- **One collection per assistant**, persisted in its own folder `data/collections/<id>/`. Deleting an
  assistant deletes that folder and its documents. The collections-manager has no delete call, so
  documents cannot be removed one by one (create a new assistant instead), and uploading a file
  whose name is already in the assistant is refused (409).
- **Metadata on every chunk:** `source`, `filename`, `title`, `doc_url`, `md_url`, `chunk_number`,
  `chunking_strategy`, `ingested_at`. The chunk id is `<source>::<chunk_number>` (from the manager).
- **Refusal without the model:** when no chunk passes the threshold, the backend answers "I don't know"
  itself, so it cannot answer from noise and the turn costs 0 tokens.
- **Stateless chat, as before:** the browser keeps the bare conversation; only the newest message is
  filled with freshly retrieved chunks. The chunks of earlier turns are never resent.
- **Uploads are untrusted:** files are stored under a sanitised name, HTML/SVG and markdown are
  served with `Content-Security-Policy: sandbox` (markdown as plain text), and only known document
  types up to 20 MB are accepted. Conversion and embedding run in a worker thread.
- **Embeddings can differ from the chat model** (`EMBED_*` vs `LLM_*` in `.env`), so you can answer
  with a frontier model and still embed locally.

## API

| method | path | |
|---|---|---|
| GET | `/api/config` | models, defaults for new assistants |
| GET / POST | `/api/assistants` | list / create (`name`, `system_prompt`, `prompt_template`, `rag`) |
| GET / PUT / DELETE | `/api/assistants/{id}` | read / update / delete (with its documents and collection) |
| POST | `/api/assistants/{id}/documents` | multipart upload of one document: ingest it |
| POST | `/api/assistants/{id}/chat` | non-streaming: `content`, `refused`, `retrieval`, `usage`, `filled_parts`, `request` |
| POST | `/api/assistants/{id}/chat/stream` | SSE: `retrieval`, then `request` + `reasoning`/`delta` + `done` (with `usage`), or a refusal |
| GET | `/static/docs/{id}/{file}` | an uploaded original or its markdown |

## Files

```text
app/main.py              FastAPI: assistants, ingestion, retrieval, chat (JSON + SSE), document serving
app/chunking.py          auto / sections / chars
static/                  index.html, app.js (UI, SSE, sources), style.css, vendor/ (marked, DOMPurify)
scripts/calibrate.py     prints top-K similarities for answerable vs unanswerable questions
samples/                 three fictional documents: .txt, .md (with ## sections), .pdf (made from samples/src/)
data/                    git-ignored, created at runtime: assistants.json, docs/, collections/
```
