"""One-key, three-call integration check on generated public text."""

import getpass
import sys
from types import SimpleNamespace
from uuid import UUID

from navigator.cloud_gemini import CloudGemini, EMBEDDING_DIMENSIONS, EMBEDDING_PROFILE
from navigator.providers import ProviderFailure


def run(key, *, send=None):
    remaining = 3

    def reserve(actor, workspace, units):
        nonlocal remaining
        if remaining <= 0 or not 1 <= units <= 24000:
            return False
        remaining -= 1
        return True

    options = {"send": send} if send is not None else {}
    provider = CloudGemini(key, reserve, **options)
    actor = SimpleNamespace(user_id=UUID(int=1))
    workspace = UUID(int=2)
    evidence = SimpleNamespace(id="synthetic.1", provenance="authored_fixture",
                               quote="In the generated example, the baseline was 20 C and the final reading was 23 C.")
    query = "What was the final temperature reading in the example?"
    doc_vector = provider.embed(actor, workspace, evidence.quote, purpose="document", consent=True)
    query_vector = provider.embed(actor, workspace, query, purpose="query", consent=True)
    answer = provider.answer(actor, workspace, query, [evidence], consent=True)
    if (len(doc_vector) != EMBEDDING_DIMENSIONS or len(query_vector) != EMBEDDING_DIMENSIONS
            or answer["citations"] != [evidence.id] or "23" not in answer["answer"] or remaining):
        raise ProviderFailure("Gemini did not return the expected fixture evidence and vector profile.")
    print(f"Gemini fixture validation passed. Three requests, profile {EMBEDDING_PROFILE}, source ID verified.")


def main():
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise SystemExit("Run in a terminal for the hidden Gemini key prompt.")
    print("The check submits generated public text to Gemini. It uses two embeddings and one short generation.")
    approval = input("Type FREE after confirming the AI Studio project has billing disabled and free quotas for both models: ")
    if approval != "FREE":
        raise SystemExit("No request made.")
    key = getpass.getpass("Gemini API key: ").strip()
    try:
        run(key)
    except (ProviderFailure, ValueError):
        raise SystemExit("Gemini fixture validation failed. The provider key and response were not logged.") from None


if __name__ == "__main__":
    main()
