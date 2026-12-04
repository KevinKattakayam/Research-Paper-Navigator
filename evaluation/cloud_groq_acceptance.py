"""One opt-in Groq call using authored public text and a confirmed Free project."""

import argparse
import os
from types import SimpleNamespace
from uuid import UUID

from navigator.cloud_groq import CloudGroq, MODEL
from navigator.providers import ProviderFailure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-free-public-fixture", action="store_true")
    args = parser.parse_args()
    key = os.environ.get("RPN_STAGING_GROQ_KEY")
    if not args.confirm_free_public_fixture or os.environ.get("RPN_CLOUD_GROQ_FREE_CONFIRMED") != "1" or not key:
        raise SystemExit("No request made. Confirm the Free plan and configure the protected Groq key.")
    used = False

    def reserve(actor, workspace, units):
        nonlocal used
        if used or not 0 < units <= 4000:
            return False
        used = True
        return True

    excerpt = SimpleNamespace(id="synthetic.1", provenance="authored_fixture",
                              quote="The generated calibration example recorded a final temperature of 23 C.")
    provider = CloudGroq(key, reserve)
    try:
        result = provider.answer(SimpleNamespace(user_id=UUID(int=1)), UUID(int=2),
                                 "What final temperature did the example record?", [excerpt], consent=True)
    except ProviderFailure as error:
        raise SystemExit(f"Groq fixture request failed: {error.code}") from None
    if result["citations"] != [excerpt.id] or "23" not in result["answer"]:
        raise SystemExit("Groq response did not match the expected fixture citation and value.")
    print(f"Groq {MODEL} returned the expected cited answer in one request.")


if __name__ == "__main__":
    main()
