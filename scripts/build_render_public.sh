#!/usr/bin/env bash
# Build the public account entry site without any guest data or PDF runtime.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
context=$(mktemp -d)
trap 'rm -rf -- "$context"' EXIT
mkdir -p "$context/web/cloud_assets"
mkdir -p "$context/app"
cp "$root/navigator/"{render_public,cloud_account}.py "$context/app/"
cp "$root/navigator/web/"{cloud_landing,cloud_account}.html "$context/web/"
cp "$root/navigator/web/cloud_assets/"{workspace.css,account.js,preview.webp} "$context/web/cloud_assets/"
entry=render_public
image=rpn-render-public
if [[ ${1:-} == --accounts ]]; then
    cp "$root/navigator/"{cloud_gemini,cloud_groq,cloud_research,cloud_ingestion,cloud_web,cloud_workspaces,private_pdf_delivery,render_accounts,reproducibility}.py "$context/app/"
    cp "$root/navigator/web/cloud.html" "$context/web/"
    cp "$root/navigator/web/cloud_assets/workspace.js" "$context/web/cloud_assets/"
    cp "$root/navigator/web/cloud_assets/research-desk.css" "$context/web/cloud_assets/"
    entry=render_accounts
    image=rpn-render-accounts
elif [[ $# != 0 ]]; then
    printf 'Usage: %s [--accounts]\n' "$0" >&2
    exit 2
fi
cat > "$context/Dockerfile" <<'DOCKER'
FROM ghcr.io/kevinkattakayam/research-paper-navigator@sha256:f6375cffe8a24c2a4710c0ef204f7c977df3805f733410e78c4d7c02e95f19fb AS reviewed_assets
FROM ghcr.io/kevinkattakayam/research-paper-navigator@sha256:8be297ad4656121bc694a982964bcb22d7587feb8acfac300f771e89bc5af480 AS approved_runtime
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=approved_runtime /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=reviewed_assets /app/navigator /app/navigator
COPY --chmod=644 app/ /app/navigator/
RUN rm -rf /app/navigator/web
COPY web /app/navigator/web
ARG ENTRY
RUN python -c "import importlib.util; import navigator.${ENTRY}; assert not any(importlib.util.find_spec(name) for name in ('pymupdf', 'pypdfium2', 'PIL'))"
USER 10001:10001
EXPOSE 10000
DOCKER
printf 'CMD ["python", "-m", "navigator.%s"]\n' "$entry" >> "$context/Dockerfile"
docker build --platform linux/amd64 --network none --build-arg "ENTRY=$entry" --tag "$image:local" "$context"
