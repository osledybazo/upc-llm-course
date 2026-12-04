"""Calibrate the similarity threshold for one assistant: print the top-K similarities for
questions its documents answer and for questions they don't, and the gap between them.

    uv run python -m scripts.calibrate <assistant_id> [top_k]

Edit ANSWERABLE / UNANSWERABLE for your own documents. Retrieval only: no LLM calls.
"""
import sys

from app.main import collection_for, query

ANSWERABLE = [
    "How much does the cloud loaf cost?",
    "Is the bakery open on Mondays?",
    "When can beginners go rowing?",
    "What happens if the wind is too strong to go out?",
    "How much does a teenager pay to join the rowing club?",
    "How do I remove limescale from the kettle?",
    "What does it mean when the light blinks red three times?",
    "How long is the kettle guaranteed for?",
]
UNANSWERABLE = [
    "Who won the 2018 football World Cup?",
    "What is the capital of Australia?",
    "How do I reset my wifi router password?",
    "How do I make a chocolate cake?",
    "What is the best way to learn to swim?",
    "Which train goes from Vilanova to Barcelona airport?",
]


def main() -> None:
    aid = sys.argv[1]
    k = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    col = collection_for(aid)
    best = {}
    for label, questions in (("ANSWERABLE", ANSWERABLE), ("UNANSWERABLE", UNANSWERABLE)):
        print(f"\n{label}")
        for q in questions:
            hits = query(col, q, top_k=k)
            best[q] = hits[0]["similarity"]
            row = "  ".join(f"{h['similarity']:.3f} {h['metadata']['source']}#{h['metadata']['chunk_number']}"
                            for h in hits)
            print(f"  {q[:58]:<58} {row}")
    lo = min(best[q] for q in ANSWERABLE)
    hi = max(best[q] for q in UNANSWERABLE)
    print(f"\nweakest best-hit of an answerable question: {lo:.3f}")
    print(f"strongest best-hit of an unanswerable one:  {hi:.3f}")
    print("usable band: " + (f"({hi:.3f}, {lo:.3f}]" if lo > hi else "none: the two groups overlap"))


if __name__ == "__main__":
    main()
