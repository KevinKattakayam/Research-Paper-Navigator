"""Shared account pages for the public site and hosted workspace."""

from pathlib import Path

WEB = Path(__file__).parent / "web"


def account_page(*, signup, enabled):
    title = "Create Account" if signup else "Sign In"
    other_title = "Sign In" if signup else "Create Account"
    intro = ("Start a free account for your research." if signup
             else "Return to your saved research.")
    page = (WEB / "cloud_account.html").read_text(encoding="utf-8")
    return (page.replace("{{title}}", title)
            .replace("{{intro}}", intro)
            .replace("{{other_title}}", other_title)
            .replace("{{other_url}}", "/sign-in" if signup else "/create-account")
            .replace("{{status}}", "Checking sign-in availability…" if enabled else
                     "Google sign-in is temporarily unavailable on this site."))
