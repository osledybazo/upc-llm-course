# Week 2 · Exercise 2 — Embeddings Explorer

**Student:** Osledy Bazó · **Partner:** none (solo) · **Demo:** `week-02/demos/03-embeddings-explorer`, local Ollama + `nomic-embed-text` (768 dimensions)

**Task 1 — meaning, not words.** I ran `/seed`, then added an off-topic recipe line (*"Whisk the butter and sugar until pale and fluffy."*), then the paraphrase *"how quick is the warehouse robot?"*. The paraphrase lands closest to *"The warehouse robot's top speed is 2.4 metres per second"* (cosine 0.865) and second to *"How fast does the robot go?"* (0.778), which shares only the word *robot* with it. Both recipe lines fall to the bottom (0.332 and 0.288):

![task 1 table](w2ex2-table.png)

**Task 2 — why the two measures always agree.** Every vector the model returns has norm 1.0000, so distance² = |a|² + |b|² − 2·a·b = 2·(1 − cosine). Distance is therefore just a decreasing function of cosine, and sorting by "highest cosine" or by "lowest distance" gives the same order. Check from the table: 0.519² = 0.269 ≈ 2·(1 − 0.865) = 0.270.

**Task 3 — trying to fool it.**

| Pair | cosine |
|---|---|
| *I love this film* ↔ *I hate this film* | 0.706 |
| *I love this film* ↔ *Me encanta esta película* (same meaning, Spanish) | 0.431 |
| *I really enjoyed this movie* ↔ *I love this film* / ↔ *I hate this film* | 0.683 / 0.504 |
| *The movie was terrible* ↔ *I hate this film* / ↔ *I love this film* | 0.677 / 0.483 |
| ***The robot is fast.*** ↔ ***The robot is not fast.*** | **0.955** |
| *The robot is slow.* ↔ *The robot is not fast.* / ↔ *The robot is fast.* | 0.937 / 0.889 |
| robot top speed (English) ↔ same sentence in Spanish / ↔ cake recipe | 0.568 / 0.390 |

*Matched what I expected:* paraphrases picked the right side. *"I really enjoyed this movie"* lands nearer *love* than *hate*, and *"The movie was terrible"* lands nearest *hate*, even though neither shares the key word.

*Surprised me:* a sentence and its negation, *"The robot is fast."* vs *"The robot is not fast."*, score **0.955**. That is closer than any true paraphrase I tried, so to the model they are almost the same point. The film pair shows the same thing: *love* vs *hate* (opposite meaning, 0.706) sits much closer than *love* vs its exact Spanish translation (same meaning, 0.431).

**What it tells me:** an embedding captures what a sentence is *about* (its topic, entities and wording) far better than what it *claims* (yes/no, like/dislike), and this model does not put the same meaning in two languages at the same point. Retrieval can find the right passage, but it cannot tell whether the passage says "fast" or "not fast". The LLM has to read it.

*Setup note:* Ollama's CDN timed out on this network, so I pulled the same model weights (nomic-embed-text v1.5, F16) from Hugging Face and named it `nomic-embed-text`. The demo code is unchanged.
