# Reproducible research demonstration

The browser fixtures generate every PDF at runtime and launch a disposable application. Run from the repository root after installing the development lock, Playwright and Chromium as documented in the README. Omit `--tessdata` to keep the fixture free of OCR recognition.

```bash
.venv/bin/python tests/browser_smoke.py --app-python .venv/bin/python --screenshot /tmp/rpn-demo.png
.venv/bin/python tests/browser_smoke.py --app-python .venv/bin/python --mock-provider
.venv/bin/python tests/browser_workspace_security.py --app-python .venv/bin/python
```

The first run imports synthetic papers, checks deduplication, renders exact highlights, inspects sections and a scientific table, verifies a unit conversion, compares evidence, reviews reporting, stress-tests a conclusion, and drafts an experiment plan. It then records review screening and extraction, executes a persisted comparison workflow, uses its output in a report, saves revisions and exports a cited Markdown file. Source deletion exercises the handling of stale and unavailable outputs.

The mocked-provider run extends those same paths with embeddings, cited Q&A, claim extraction, contradiction review, academic discovery, authorized fixture import, candidate gap investigation and counterexample screening. Mock responses demonstrate application behavior. Scientific validity, live provider reliability and the underlying models' performance require separate checks.

The authenticated run starts HTTPS with a certificate generated for the fixture. It signs into two accounts, moves between authorized workspaces, uploads a PDF, searches and inspects a citation, then verifies that another account cannot retrieve the same highlighted source URL. The screenshot in the README is the actual credential-free browser at the exact source viewer. [Release acceptance](RELEASE_ACCEPTANCE.md)
