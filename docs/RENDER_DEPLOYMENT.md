# Render Free portfolio deployment

Deploy one Docker web service from the history-free V2 source candidate. FastAPI serves the demo UI, SQLite-backed evidence search and report downloads from the same origin. The existing local Docker command, Compose configuration, database, authenticated workspace mode and research API remain available for persistent operation. A Vercel Hobby portfolio needs only a link to the verified Render HTTPS URL.

## Hosting limits and ₹0 gate

Verified against the provider documentation on 2026-12-03.

| Service | Relevant limit |
| --- | --- |
| Render Free web service | One instance per service with 512 MB RAM and 0.1 CPU. The workspace shares 750 free running instance hours per calendar month. After 15 idle minutes the service spins down. The next request can take about one minute. Restarts and redeploys erase local files. Free web services have no persistent disks, SSH shell, horizontal scaling or one-off jobs. [Free service limits](https://render.com/docs/free), [compute sizing](https://render.com/articles/from-side-project-to-production-scaling-your-first-app) |
| Render Hobby usage | Render lists 5 GB of outbound transfer and 500 Starter pipeline minutes per month for Hobby. Confirm the available bandwidth, minutes, existing resources and payment settings in Billing before deployment. This plan uses a Hobby workspace without a payment method. Render then suspends Free services on bandwidth exhaustion and disables new builds on build-minute exhaustion. [Free service limits](https://render.com/docs/free), [build pipeline](https://render.com/docs/build-pipeline), [bandwidth accounting](https://render.com/docs/outbound-bandwidth), [Hobby transfer allowance](https://render.com/hosting/docker) |
| Vercel Hobby | Personal, non-commercial use. The published limits include 100 GB fast data transfer, 10 GB fast origin transfer, 100 hours of build execution and one concurrent build. Hobby CLI source uploads are limited to 100 MB. A portfolio hyperlink requires no additional project or backend runtime. [Hobby limits](https://vercel.com/docs/limits), [fair use](https://vercel.com/docs/limits/fair-use-guidelines) |

If the intended Render workspace has a payment method attached, stop at the billing check. Resolve a no-payment workspace with the owner before any deploy. Use the free `onrender.com` hostname. Preview services, disks, managed databases, domains, dedicated workers and scheduled keep-alive traffic are outside this configuration.

## Demo behavior and safety

- The process binds to `0.0.0.0` on Render's supplied `PORT` and uses the exact hostname from `RENDER_EXTERNAL_HOSTNAME` as its trusted host. `/healthz` confirms liveness. `/readyz` checks the generated SQLite corpus after startup. Render supplies the service hostname on health checks. [Web service behavior](https://render.com/docs/web-services), [health checks](https://render.com/docs/health-checks)
- The existing image runs as UID 10001. The demo uses one Uvicorn worker, an eight-connection concurrency limit, a three-second idle keep-alive and a ten-second graceful drain. A normal shutdown removes its private temporary directories. On a fresh start, two authored one-page PDFs are generated and parsed with native text extraction. The application prepares the reports, citations and red-outline PNG previews before accepting traffic. Startup enforces a 4 MiB budget for the fixture SQLite files and previews.
- Public routes offer fixed synthetic research outputs and a bounded read-only lexical search with a 160-character query and at most six results. The demo accepts zero upload bytes and rejects request bodies. It exposes no private workspace, provider settings, job submission, file import or administrative endpoints. Queries are not written to application storage. Their URLs may still be visible to infrastructure logs, so the demo is for sample research only.
- No native PDF workers are launched in this profile. Render's runtime support for the required Landlock and seccomp controls is unverified. Only the generated fixture bytes reach the parser, during startup. All displayed evidence resolves to the fixture corpus and passage coordinates. The startup workflow is executed offline and never starts a background coordinator. The existing PDF worker checks remain mandatory in persistent mode.
- The public workspace is disposable and read-only. Temporary editable workspaces and private uploads are disabled under the current Render confinement and abuse limits. Readers can export the generated brief as Markdown, HTML, JSON, CSV, BibTeX or RIS. The local operating mode retains its writable and persistent workspaces. Render Free Postgres expires after 30 days and would require database integration. External object storage would add an egress and retention boundary without preserving the existing SQLite transaction model. The startup seed and exports satisfy the demo's persistence needs. [Free PostgreSQL and external traffic limits](https://render.com/docs/free)
- Invite-only mode uses the existing workspace membership and session middleware with a single provisioned account and the same read-only demo. It requires a verified, explicit list of trusted TLS proxy IPs. Cookies use Secure, HttpOnly and SameSite=Strict. HTTPS and exact Origin checks occur before login, and authenticated mutations require CSRF. Sessions and workspaces reset after a cold start. The Render blueprint stays in public sample mode until proxy addresses can be independently verified for the chosen deployment. Never configure wildcard forwarded header trust.

## Environment

| Variable | Value |
| --- | --- |
| `PORT` | Supplied by Render. Local default `10000`. |
| `RENDER_EXTERNAL_HOSTNAME` | Supplied by Render. Keep the platform hostname for health checks. |
| `RPN_DEMO_HOST` | Bare trusted hostname for local testing when the Render variable is absent. Use `127.0.0.1` for loopback. |
| `RPN_DEMO_PASSWORD` | Omit for public sample mode. For a verified invite-only deployment, store a strong generated password in the service's secret settings and share it through a private channel. Username is `recruiter`. |
| `FORWARDED_ALLOW_IPS` | Omit for public mode. Invite-only mode accepts a comma-separated list of exact, verified proxy IPs. |

The demo does not read persistent storage paths, OCR configuration, provider models, keys or discovery settings. Keep those values off the service.

## External AI compatibility

The current adapters use OpenAI Embeddings and structured OpenAI Responses, with explicit consent, per-workspace credentials, durable pre-call reservation, and returned-citation validation. Gemini is a candidate for a future **private opt-in** adapter. As of the verification date, Google lists stable `gemini-3.1-flash-lite` with free standard input and output. Actual requests per minute, input tokens per minute, and requests per day are project-specific and must be checked in AI Studio. Free-tier content and outputs can be used to improve Google products, and the terms describe possible human review. Keep confidential content and personal data out of any unpaid request. Grounding is outside the proposed zero-cost profile. [Model and pricing](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite), [quotas](https://aistudio.google.com/docs/rate-limits), [Google terms](https://aistudio.google.com/docs/terms)

Run `python -m evaluation.gemini_contract` to check request mapping, response decoding and token accounting without credentials or network access. The fixture covers query refinement. The proposed live compatibility path is a provider-specific `generateContent` transport for the stable model, one bounded text request, JSON structured output, tool-free generation, local schema validation and exact citation validation. Map Gemini token usage and errors into the existing budget interface, and use separate request accounting and provenance so displayed output identifies its source. Gemini supports a subset of JSON Schema, so exercise every supported task schema against offline fixtures before adding a configuration flag. Enable the transport only after owner approval and verification of an eligible project with billing unlinked and a durable request cap. The existing OpenAI model or base URL settings alone do not establish Gemini compatibility. The hosted sample uses the offline modules and authored claim fixtures. [Structured output](https://aistudio.google.com/docs/structured-output), [OpenAI compatibility](https://aistudio.google.com/docs/openai)

## Private source and dashboard authorization

Use the existing private [Research-Paper-Navigator repository](https://github.com/KevinKattakayam/Research-Paper-Navigator) and its dedicated `deployment/render-demo` branch. The first deployment commit must be a root commit assembled from the previously verified history-free `cf79291` archive and the reviewed application and deployment changes through the current revision. The package excludes the original Git objects, legacy indexes, PDFs, private databases, credentials, unreviewed figures and research outputs. Keep the current development branches and repository visibility as they are.

The reviewed source candidate remains a local artifact until the hosting rights review is complete. Artifex describes its AGPL conditions for server applications and offers commercial licensing. The repository has no recorded approval for an AGPL corresponding-source offer or applicable commercial grant. Obtain a documented hosting basis and approval for any required source offer before uploading this candidate. [Repository privacy audit](REPOSITORY_PRIVACY_AUDIT.md), [Artifex licensing](https://artifex.com/licensing)

Render deploys the selected branch. GitHub App permissions are granted at the repository level, so branch selection does not restrict the app's potential access to the other branches. Before installing or using that integration, verify the repository's actual visibility and confirm the access grant is compatible with protecting the inherited private history. [Render Git provider setup](https://render.com/docs/git-provider), [GitHub App permissions](https://docs.github.com/en/apps/using-github-apps/reviewing-and-modifying-installed-github-apps)

After those gates:

1. Run `gh auth login --hostname github.com --git-protocol https --web` from your terminal if the current GitHub login has expired. Complete the verification in GitHub and run `gh auth setup-git --hostname github.com` if Git HTTPS needs credentials. Verify the repository with `gh repo view KevinKattakayam/Research-Paper-Navigator --json isPrivate,visibility,url`.
2. Review the local branch with `git rev-list --count deployment/render-demo`, `git rev-list --parents deployment/render-demo` and `git ls-tree -r --name-only deployment/render-demo`. The first publication has one parentless commit. Confirm the remote branch is absent with `git ls-remote --heads origin refs/heads/deployment/render-demo`, then push the explicit ref with `git push origin refs/heads/deployment/render-demo:refs/heads/deployment/render-demo`. Fetch and verify the published ref matches the local commit.
3. Sign in to the existing Render account at [Render Dashboard](https://dashboard.render.com/). In the intended Hobby workspace, check Billing for the no-payment and free-usage conditions above. Under **Account Settings → Git Deployment Credentials**, authorize GitHub for the existing repository only after the access review. Use **New → Web Service** to choose the private repository and branch `deployment/render-demo`. Confirm the name `research-paper-navigator`, **Docker**, **Free**, Dockerfile `./Dockerfile`, command `python -m navigator.render_demo`, health path `/readyz`, and automatic deploys off. The same values are in `render.yaml` if using **New → Blueprint** with the deployment branch. Inspect the resource preview before creating the service. [Blueprint schema](https://render.com/docs/blueprint-spec)
4. Verify the resulting HTTPS URL before adding it to the existing Vercel portfolio.

## Acceptance and maintenance

Local regression tests with Python 3.12 and the locked developer environment:

```bash
env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE python -m pytest -q
docker build -t rpn-render-demo:local .
docker run --rm --cpus=.1 --memory=512m --memory-swap=512m --read-only \
  --tmpfs /tmp:rw,nosuid,nodev,noexec,size=16m --cap-drop ALL --security-opt no-new-privileges \
  -p 127.0.0.1:18120:18120 -e PORT=18120 -e RPN_DEMO_HOST=127.0.0.1 \
  rpn-render-demo:local python -m navigator.render_demo
```

Run `curl -fsS http://127.0.0.1:18120/readyz` after startup and use `python tests/browser_render_demo.py http://127.0.0.1:18120 --browser-executable /usr/bin/google-chrome` from a separate terminal with Playwright installed. Repeat with a new disposable container to check cold-start recovery.

For live acceptance, run the same Chromium check with the assigned HTTPS origin. Check both status endpoints, HTTPS redirection, exact citation text, PNG highlighting, analysis records, export, upload rejection, and missing private/settings endpoints. In public mode, the account and workspace APIs must be absent. If invite-only mode is approved, also check unauthenticated access, cookies and workspace membership against the real ingress. Give the service at least 15 idle minutes without external pings, then record wake time and repeat readiness and one citation/export path. In the dashboard, record plan, CPU, peak memory, restart events and bandwidth under this bounded smoke. No load tests are required on the live Free plan. [Render shutdown behavior](https://render.com/docs/deploys)

Monitor included hours, bandwidth and build minutes through Billing. Commit future source changes as descendants of the deployment branch after applying and auditing the reviewed paths. Preserve the isolated ancestry by keeping development merges out of this branch. Push the same explicit ref and use **Manual Deploy → Deploy latest commit** on the existing Render service. Recheck plan terms, dependencies, startup and evidence navigation when updating. Keep any provider credentials and research backups in the separate local operating environment.
