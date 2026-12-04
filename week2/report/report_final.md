# Week 2 · Final Project — EASY-RAG

**Student:** Osledy Bazó · **Partner:** none (solo) · **Repository:** https://github.com/osledybazo/upc-llm-course (code in `week2/easy-rag/`)

I grew EASY-ASSISTANT (Exercise 1) into **EASY-RAG**. An assistant now has many documents, stored as chunks in **its own collection**. On every turn it sends the model only the few chunks that match the question by meaning. The app talks to the collection only through the course's `collections-manager` (`create_collection` / `insert` / `query`, as a uv path dependency), and never imports ChromaDB. Chat: `qwen3:1.7b`; embeddings: `nomic-embed-text`, both on local Ollama. Run instructions are in `week2/easy-rag/README.md`.

## How ingestion and retrieval flow

```
UPLOAD  file ─▶ markitdown ─▶ markdown ─┬─▶ original + .md saved under /static/docs/<assistant>/
                                        ├─▶ chunk: auto | sections | chars (settings per assistant)
                                        └─▶ insert(collection, chunk, metadata) — source, title, doc_url,
                                              md_url, chunk_number, chunking_strategy, ingested_at
CHAT    question ─▶ query(top_k=K) ─▶ similarity ≥ threshold? ─┬─ none ─▶ "I don't know" (no LLM call)
                                                               └─ some ─▶ chunks + provenance = {context}
        [system] + bare history + template({context}, {user_input}) ─▶ LLM ─▶ answer + sources + usage
```

**Upload.** The backend converts the file to markdown and keeps both the original and the markdown under `/static`. It then cuts the markdown into chunks and inserts each one with its metadata. **Chat.** The user's message is the query. The top-K hits are split by the threshold; the kept ones are formatted as `[title · chunk n · url · similarity]` blocks and fill the same template as Exercise 1. The browser keeps only the bare conversation, so earlier turns' chunks are never resent.

## The settings I settled on

- **Chunking: `auto`, 350 characters, overlap 50, heading level 2.** `auto` cuts at the document's own `##` headings, splits sections longer than 350 characters, and uses a sliding window when there are no headings at all. I added it because in Exercise 3 a PDF lost its headings in conversion, and `sections` stored the whole PDF as one chunk.
- **K = 4.** The answer usually sits in the first one or two chunks; four gives the model a little context around it for only ~350 tokens.
- **Threshold = 0.52.** I measured it instead of guessing (`scripts/calibrate.py`): with 350-character chunks every answerable question's best chunk scored ≥ 0.543, while unrelated questions scored 0.43–0.51. With 800 or 500 characters the two groups overlapped more.

## Three documents, one assistant: did retrieval pick the right one?

One assistant, three fictional documents (so the model can't know them): a bakery (`.txt`), a rowing-club handbook (`.md` with `##` sections) and a kettle manual (`.pdf`), giving 7 + 9 + 8 = 24 chunks. I asked questions that **only one** of them answers, and in every case all 4 retrieved chunks came from the right document:

| Question | Retrieved from (top similarity) | Answer |
|---|---|---|
| How much does the cloud loaf cost? | `nimbus-bakery.txt` only (0.680) | 4.80 € ✓ |
| When can beginners go rowing? | `rowing-club-handbook.md` only (0.694) | Saturdays, with a coach ✓ |
| What does it mean when the kettle light blinks red three times? | `kettle-manual.pdf` only (0.712) | "empty or below the minimum", ~✓ (it said *temperature* where the manual says *line*) |
| How long is the kettle guaranteed for? | `kettle-manual.pdf` only (0.670) | three years ✓ |

**An answer with its provenance.** Under the answer: each chunk used, its document (a link to the original in `/static`; `md` opens the markdown), its chunk number and similarity, and the token usage. On the right is the retrieval table.

![answer with provenance](easyrag-provenance.png)

**An honest refusal.** *"Who won the 2018 football World Cup?"* Its best chunk scored 0.509, under 0.52, so the backend says it does not know **without calling the model** (0 tokens), and shows the closest chunks so you can see why:

![refusal](easyrag-refusal.png)

The gate cannot catch everything. *"What is the best way to learn to swim?"* scores 0.566 against the rowing handbook (water, safety…), higher than some real questions, so its chunks pass. Here the grounded template is the second line of defence: the model answered *"I do not know. The provided context does not contain information about swimming…"*. Raising the threshold to block it would also have blocked the kettle error-code question (0.543).

## prompt_tokens: Exercise 1 vs EASY-RAG

Same knowledge, same six questions, in one conversation. In Exercise 1 the three documents are pasted into one text file (6,611 characters), because that app takes the whole file every turn:

| Turn | 1 | 2 | 3 | 4 (World Cup) | 5 (swim) | 6 |
|---|---|---|---|---|---|---|
| Exercise 1: whole file every turn | 1,803 | 1,831 | 1,871 | 1,916 | 1,957 | 1,987 |
| EASY-RAG: top-4 chunks over 0.52 | **639** | **617** | **687** | **0** (refused) | **764** | **842** |

**What changed:** the prompt no longer grows with the size of the knowledge, only with the conversation. Each turn ships four chunks of at most 350 characters, whether the assistant holds three documents or three hundred. Exercise 1's cost grows with every document added, and it paid 1,916 tokens just to say it did not know who won the World Cup. Here the slow growth (617 → 842) is the bare chat history, not the documents.
