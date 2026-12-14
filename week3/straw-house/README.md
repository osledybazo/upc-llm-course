# Week 3 · Exercise 1 — The Straw House Emergency

A modified copy of the course demo
[`week-03/demos/01-function-calling`](https://github.com/granludo/ludo-engsoft/tree/main/week-03/demos/01-function-calling)
by Marc Alier (CC BY-NC-SA 4.0). You play the wolf; the assistant is now **the youngest pig, in
the straw house**. His only tool is a phone call to his **elder brother in the brick house**.

## What changed (all in `three_pigs_function_calling.py`)

1. **The character (`SYSTEM_PROMPT`).** The youngest pig: scared, knows his straw house will not stop
   the wolf, knows his elder brother has a brick house nearby and his middle brother lives in the
   stick house on the way. A knock alone is not an emergency. Once safe in the brick house he laughs
   at the wolf. The instruction *"If you have access to tools and you are in danger, USE THEM!"* is kept.
2. **The tool (`AVAILABLE_TOOLS`).** `call_hunter` is replaced by `call_elder_brother(message, threat)`.
   The description says who the brother is, why he can help, and **when to call** ("the wolf has said
   who he is or threatened you … not just because someone knocks"). Both parameters are required:
   `message` is what the pig says on the phone, and `threat` is what the wolf said or did. Having to
   name a threat is a second nudge not to call on a plain knock.
3. **The brother's answer (`call_elder_brother`).** It returns: *"Run to my house right now! And pick up
   our middle brother from the stick house on the way — bring him too, just in case…"*

Small fixes so the rest of the program follows the new tool instead of being hard-wired to the hunter:

- **Running the tool:** a `TOOL_FUNCTIONS` name → function map and `execute_tool_call()`, which reports
  bad arguments or an unknown name back to the model instead of crashing.
- **Display:** the "FUNCTION CALLED" panel prints whatever arguments the model sent, and the labels show
  the new tool's name.
- **Repeated calls:** if the model asks for another tool call in its follow-up, it is executed too, up to
  `MAX_TOOL_ROUNDS = 3`. The original assumed the follow-up was always text and ignored any tool call in it.

## Run it

```bash
cd week3/straw-house
cp .env.example .env            # local Ollama by default; or point it at any OpenAI-compatible API
ollama serve && ollama pull qwen3.5:9b
uv sync
uv run three_pigs_function_calling.py
```

Choose **2** and play the wolf: `knock knock`, then threaten to blow the straw house down, then
follow the pigs to the brick house and huff and puff.

## What happened, by model (local Ollama)

| Model | `knock knock` | Threat | At the brick house |
|---|---|---|---|
| `qwen3.5:9b` (used) | no call (`stop`), nervous "W-who is that?!" | `tool_calls` → `call_elder_brother` with both arguments written in character | mocks the wolf, no calls |
| `qwen3:1.7b` | **calls** (message "Who is it?"), as the original demo also did with the hunter | calls, but leaves out `threat`; in one run it kept calling until the cap | never mocks: keeps "running to the stick house" |
| `ministral-3:14b` | no call | writes the call **as text** (`{call_elder_brother}{…}`) with `finish_reason: stop`, so nothing is executed | mocks the wolf |

With `qwen3.5:9b`, two full runs behaved the same. A third hung on the follow-up after the call
(the demo has no request timeout).

## License

Derived from the course demo © 2026 Marc Alier i Forment (UPC), licensed under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/); this modified version is
shared under the same license.
