"""One opt-in Groq call using authored public text and a confirmed Free project."""

import argparse
import os
import re
from types import SimpleNamespace
from uuid import UUID

from navigator.cloud_groq import CloudGroq, GROQ_MAX_RESERVATION, MODEL, MODELS
from navigator.providers import ProviderFailure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-free-public-fixture", action="store_true")
    parser.add_argument("--model", choices=MODELS, default=os.environ.get("RPN_CLOUD_GROQ_MODEL", MODEL))
    args = parser.parse_args()
    key = os.environ.get("RPN_STAGING_GROQ_KEY")
    if not args.confirm_free_public_fixture or os.environ.get("RPN_CLOUD_GROQ_FREE_CONFIRMED") != "1" or not key:
        raise SystemExit("No request made. Confirm the Free plan and configure the protected Groq key.")
    if args.model not in MODELS:
        parser.error("Choose a supported Groq research model.")
    from navigator.cloud_groq_sdk import sdk_json
    used = False

    def reserve(actor, workspace, units):
        nonlocal used
        if used or not 0 < units <= GROQ_MAX_RESERVATION:
            return False
        used = True
        return True

    excerpt = SimpleNamespace(id="synthetic.1", provenance="authored_fixture",
                              quote="The generated calibration example recorded a final temperature of 23 °C.")
    provider = CloudGroq(key, reserve, model=args.model, send=sdk_json)
    try:
        result = provider.answer(SimpleNamespace(user_id=UUID(int=1)), UUID(int=2),
                                 "What final temperature did the example record?", [excerpt], consent=True)
    except ProviderFailure as error:
        raise SystemExit(f"Groq fixture request failed: {error.code}") from None
    temperature = re.search(r"(?<![\d.−+\-])23\s*(?:°\s*C\b|(?:degrees?\s+)?Celsius\b)",
                            result["answer"], re.IGNORECASE)
    if result["citations"] != [excerpt.id] or not temperature:
        raise SystemExit("Groq response did not match the expected fixture citation and value.")
    print(f"Groq {args.model} returned 23 °C with citation {excerpt.id} in one request.")


if __name__ == "__main__":
    main()
