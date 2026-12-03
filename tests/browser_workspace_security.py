"""Opt-in Chromium acceptance against an authenticated HTTPS fixture deployment."""

import argparse
import json
import os
import re
import socket
import ssl
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from browser_smoke import FIXTURES, open_stage

APP = """
import sys
import uvicorn
from navigator.admin import provision_workspace
from navigator.api import create_app
from navigator.auth import AccountStore
from navigator.workspace_app import create_workspace_app

root, origin, fd, certificate, key = sys.argv[1:]
registry = AccountStore(root)
app = create_workspace_app(root, origin, create_app)
uvicorn.run(app, fd=int(fd), ssl_certfile=certificate, ssl_keyfile=key, access_log=False)
"""
PROVISION = """
import json
import sys
from navigator.admin import provision_workspace
from navigator.auth import AccountStore

root = sys.argv[1]
registry = AccountStore(root)
registry.initialize()
registry.create_account("researcher-one", "generated browser fixture password")
registry.create_account("researcher-two", "generated browser fixture password")
first = provision_workspace(registry, "researcher-one", "Calibration studies")
second = provision_workspace(registry, "researcher-two", "Sensor studies")
registry.grant(second, "researcher-one")
print(json.dumps({"first": first, "second": second}))
"""


def wait_for_https(url, process):
    context = ssl._create_unverified_context()  # This test generates its own loopback certificate.
    for _ in range(90):
        if process.poll() is not None:
            break
        try:
            with urllib.request.urlopen(url + "/readyz", context=context, timeout=0.5) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("The authenticated fixture did not start.")


def sign_in(page, username):
    page.get_by_label("Username", exact=True).fill(username)
    page.get_by_label("Password", exact=True).fill("generated browser fixture password")
    page.get_by_role("button", name="Sign in", exact=True).click()


def exercise(url, directory, identities, executable):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=executable)
        context = browser.new_context(ignore_https_errors=True, viewport={"width": 390, "height": 844})
        page = context.new_page()
        first = f"/w/{identities['first']}"
        second = f"/w/{identities['second']}"
        page.goto(url)
        sign_in(page, "researcher-one")
        page.get_by_role("link", name="Calibration studies").click()
        expect(page.get_by_text("Calibration studies · owner")).to_be_visible()
        page.get_by_label("PDF files").set_input_files(directory / "quartz.pdf")
        page.get_by_role("button", name="Import PDFs").click()
        expect(page.get_by_text("quartz.pdf · imported")).to_be_visible()
        open_stage(page, "Scientific analysis")
        query = page.get_by_role("searchbox", name="Keywords", exact=True)
        query.fill("benchmark")
        query.press("Enter")
        cite = page.get_by_role("link", name="quartz.pdf · Page 1 · 1. Methods")
        expect(cite).to_have_attribute("href", re.compile(first + "/api/evidence/"))
        source = cite.get_attribute("href")
        cite.click()
        expect(page.get_by_role("img", name="Page 1, with the cited passage outlined")).to_be_visible()
        page.get_by_role("link", name="Research Paper Navigator", exact=True).click()
        page.get_by_role("link", name="Sensor studies").click()
        expect(page.get_by_text("Sensor studies · member")).to_be_visible()
        expect(page.get_by_text("Your library is empty.")).to_be_visible()
        open_stage(page, "Settings")
        expect(page.get_by_role("link", name="Switch workspace", exact=True)).to_be_visible()
        settings = page.get_by_role("region", name="Provider access and usage")
        expect(settings.get_by_text("External processing requires a workspace owner.", exact=True)).to_have_count(2)
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("button", name="Sign in")).to_be_visible()
        assert context.request.get(url + source).status == 401
        sign_in(page, "researcher-two")
        page.get_by_role("link", name="Sensor studies").click()
        expect(page.get_by_text("Sensor studies · owner")).to_be_visible()
        assert context.request.get(url + source).status == 404
        assert context.request.get(url + second + source.removeprefix(first)).status == 404
        assert page.locator("body").evaluate("(element) => element.scrollWidth <= window.innerWidth")
        browser.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-python", required=True)
    parser.add_argument("--browser-executable")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rpn-auth-browser-") as root, socket.socket() as sock:
        directory = Path(root)
        certificate, key = directory / "fixture.crt", directory / "fixture.key"
        env = {"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"}
        subprocess.run([args.app_python, "-c", FIXTURES, root], check=True, env=env)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=127.0.0.1", "-keyout", str(key), "-out", str(certificate)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        storage = str(directory / "accounts")
        identities = json.loads(subprocess.check_output([args.app_python, "-c", PROVISION, storage], env=env))
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        url = f"https://127.0.0.1:{sock.getsockname()[1]}"
        fd = str(sock.fileno())
        with (directory / "server.log").open("wb") as output, subprocess.Popen(
            [args.app_python, "-c", APP, storage, url, fd, str(certificate), str(key)],
            env=env, pass_fds=(sock.fileno(),), stdout=output, stderr=output,
        ) as server:
            try:
                wait_for_https(url, server)
                exercise(url, directory, identities, args.browser_executable)
                print("Chromium authenticated workspace smoke passed.")
            finally:
                server.terminate()
                server.wait(timeout=15)


if __name__ == "__main__":
    main()
