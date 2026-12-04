# Week 2 · Exercise 3 — Collections, ingestion and the retrieval gate

**Student:** Osledy Bazó · **Partner:** none (solo) · **Models:** local Ollama, `nomic-embed-text` (embeddings) + `qwen3:1.7b` (answers)

**Task 1 — a collection is a database.** I used `/add` to store four chunks about Barcelona transport, under sources `bcn-transport` (chunks 0–2) and `bcn-sights` (chunk 0). Then I quit. On the second run the banner said *"persisted on disk at ./collections-store and holds 4 chunks"*, and `/list` showed all four. Queries that avoid the chunks' own words still found the right chunk: *"how do I reach the planes from downtown?"* → the L9-airport chunk (0.571, `bcn-transport` #1); *"can I rent a bicycle?"* → the Bicing chunk (0.636, `bcn-transport` #2).
**What persisted:** each chunk's text, its metadata (source, chunk_number) and its embedding vector. They live in the demo's `collections-store/` folder: `chroma.sqlite3` holds the texts, ids and metadata, and a folder named by UUID holds the vector index (`data_level0.bin`, `header.bin`, …).

**Task 2 — one real document, two chunkings.** Document: our own lecture notes, *"Retrieving by meaning: embeddings"* (7-page PDF → 12,491 characters of markdown). **`chars` (800/100) produced 18 chunks; `sections` produced 1 chunk.** I asked both collections the same three questions:

| Question | `bychars`: top similarity · prompt tokens | `bysections`: similarity · prompt tokens | Answers |
|---|---|---|---|
| Who invented the vector space model, and in what year? | 0.62 · 928 | 0.50 · 3,523 | both: Salton, 1975 ✓ |
| Why was the word *bank* a problem for older embeddings? | 0.66 · 964 | 0.64 · 3,560 | both correct ✓ |
| How many numbers does nomic-embed-text produce? | 0.67 · 1,058 | 0.58 · 3,650 | both: 768 ✓ |

**Observation:** `chars` retrieved better for this document. The PDF-to-markdown conversion kept the headings (*"2 · A short history…"*) only as plain lines, with no `##`. So `sections` had nothing to cut at and stored the **whole document as one chunk**. That is static RAG in disguise: every question sends the whole document (~3,500 tokens instead of ~1,000), and the one vector averages every topic, so its similarity is lower and less specific. Both still answered correctly here only because the document is short. `sections` should win on a document with real markdown headings; for a PDF, check the chunk count before trusting it. *(The demo's `markitdown` lacks PDF support, so I ran `uv run --with "markitdown[pdf]" ingest.py …`.)*

**Task 3 — the threshold band.** I pointed `PERSIST_PATH` at a copy of my store with `COLLECTION=bychars`. The demo also ingested its own `knowledge.txt` (+15 chunks, 33 in total). Scores: an off-topic question, *"How long should I boil spaghetti to get it al dente?"*, peaked at **0.452**. A real question (*bank*) scored **0.597–0.661**, and a paraphrased real one (*"Which researcher first treated documents as points you can measure?"*, answer Salton ✓) scored **0.520–0.597**.

![off-topic at 0.46](w2ex3-offtopic.png)
![real question at 0.46](w2ex3-real.png)

**At `/threshold 0.46`** the spaghetti question injects nothing, while both real questions still get all 4 chunks. **At 0.60** the real question drops to 3 chunks and the paraphrased one would get none (its best is 0.597). **At 0.67** even the direct real question starves. **My usable band: about 0.46–0.59**, a gap of only ~0.15.

**Why it cannot be hard-coded:** the similarity scale belongs to the embeddings model (on nomic, even unrelated text scores ~0.4, not 0) and also depends on the corpus, chunk size and how users phrase questions. Here a paraphrase scored ~0.06 lower than a direct question. A value that is safe for one model and corpus will let noise through or starve real questions in another, so it has to be calibrated per application, with the grounded system prompt as a second line of defence.
