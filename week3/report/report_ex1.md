# Week 3 · Exercise 1 — The Straw House Emergency

**Student:** Osledy Bazó · **Partner:** none (solo) · **Repository:** https://github.com/osledybazo/upc-llm-course (code in `week3/straw-house/`)

I changed the course demo in one file, `three_pigs_function_calling.py`. **`SYSTEM_PROMPT`:** the youngest pig, scared in his straw house, who knows about the brick house; I kept *"if you have tools and you are in danger, use them"*. **The tool:** `call_hunter` became `call_elder_brother(message, threat)`; its description says to call when the wolf identifies himself or threatens, *not* on a plain knock, and the required `threat` makes the model name what the wolf said or did. **The brother's answer:** *"Run to my house right now! And pick up our middle brother from the stick house on the way…"*.

Model: `qwen3.5:9b` on local Ollama. `qwen3:1.7b` called the brother on a plain "knock knock" (the unmodified demo also called the hunter on the knock), and `ministral-3:14b` wrote the call as plain text, so nothing ran. Details are in `week3/straw-house/README.md`.

**The API response where the model calls `call_elder_brother`.** `finish_reason` is `tool_calls`, `content` is empty, and both arguments were written by the model. Below it, the program runs the function and shows its result:

<img src="w3ex1-toolcall.png" alt="tool call" style="width:84%">

**The pigs mocking the wolf from the brick house** (no more tool calls, `finish_reason: stop`):

<img src="w3ex1-mock.png" alt="mocking the wolf" style="width:84%">

**When did it decide to call, and why not earlier?** The model called at my second message, *"I am the Big Bad Wolf! … I'll blow your straw house down!"*. It did not call at *"knock knock"* (it answered *"Oink?! W-who is that?!"*, `finish_reason: stop`), because a knock carries no threat yet: the prompt says to ask who it is, the tool description says to call only once the wolf has identified himself or threatened, and the required `threat` argument would have had nothing to put in it.

**Who executed the function?** The program did, not the model. The model only returned a request: a function name plus JSON arguments, with empty `content` and `finish_reason: tool_calls`. My Python code looked `call_elder_brother` up in `TOOL_FUNCTIONS`, ran it, and appended its return value as a `role: "tool"` message. The brother's words are a fixed string in my Python file, and the model only saw them in the next request I sent (the follow-up "API Request" panel).
