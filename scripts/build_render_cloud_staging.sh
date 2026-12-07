#!/usr/bin/env bash
# Package only the cloud fixture application. This does not upload or deploy it.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
wheels=$(realpath "${1:?Pass the reviewed PDFium and Pillow wheel directory}")
profile=${2:-fixture}
groq_wheels=${3:-}
if [[ -n "$groq_wheels" ]]; then
    groq_wheels=$(realpath "$groq_wheels")
fi
if [[ "$profile" != fixture && "$profile" != qualified && "$profile" != qualified-gemini ]]; then
    printf '%s\n' 'Choose fixture, qualified, or qualified-gemini.' >&2
    exit 2
fi
context=$(mktemp -d)
trap 'rm -rf -- "$context"' EXIT
mkdir -p "$context"/{evaluation,wheels,navigator/web/cloud_assets,navigator/web/assets}
frontend="$root/navigator/web/research-desk-ui"
mkdir -p "$context/frontend"
cp -R "$frontend"/. "$context/frontend/"
# Build in the disposable Linux context. The shared workspace may be mounted on
# a filesystem that disallows npm's .bin symlinks; it must not affect packaging.
(cd "$context/frontend" && npm ci --ignore-scripts --no-audit --no-fund && npm run build)
(
    cd "$wheels"
    sha256sum -c <<'CHECKSUMS'
dc31aea5b0fb9fefc9b537a65f4113980b2c40798445736a7e6565bc85161e37  pypdfium2-5.15.2-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
42d63be3af4f9b951b199b0a9d23365d37ab14687e6d77b74940432c8515c4ca  pillow-13.0.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
CHECKSUMS
    cp pypdfium2-5.15.2-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl \
       pillow-13.0.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl "$context/wheels/"
)
cd "$root"
cp navigator/{__init__,cloud_account,cloud_auth,cloud_discovery,cloud_errors,cloud_gemini,cloud_groq,cloud_research,cloud_ingestion,cloud_pdf_storage,cloud_web,cloud_workspaces}.py "$context/navigator/"
cp navigator/{cloud_bge,cloud_claims,cloud_numerical,cloud_scientific_records,cloud_synthesis,cloud_stress,cloud_experiment,cloud_literature,cloud_workflows,cloud_reports,table_provenance}.py "$context/navigator/"
cp navigator/cloud_groq_sdk.py "$context/navigator/"
if [[ -n "$groq_wheels" ]]; then
    mkdir "$context/groq-wheels"
    cp "$groq_wheels"/*.whl "$context/groq-wheels/"
    cp requirements-groq.lock "$context/"
fi
cp navigator/{discovery,discovery_http,evidence_text,gemini_provider,impact_schema,literature_schema,pdf_confinement,pdf_types}.py "$context/navigator/"
cp navigator/{private_pdf_delivery,providers,render_cloud_staging,report_schema,retrieval,store,workflow_schema}.py "$context/navigator/"
cp navigator/{admin,answers,auth,claims,comparisons,experiment,gaps,impact,literature,numerical,orchestration,render_demo,reports,reproducibility,research_provider,stress,synthesis,workflows,workspace_app}.py "$context/navigator/"
cp evaluation/{cloud_groq_acceptance,pdfium_probe,synthetic_pdf}.py "$context/evaluation/"
cp navigator/web/{cloud,cloud_account,cloud_landing,cloud_guest}.html "$context/navigator/web/"
cp navigator/web/cloud_assets/{account.js,workspace.js,workspace.css,research-desk.css,guest.css,guest.js,preview.webp,study-comparison.webp} "$context/navigator/web/cloud_assets/"
cp -R "$context/frontend/dist" "$context/navigator/web/cloud_app"
cp navigator/web/assets/demo.js "$context/navigator/web/assets/"
cat > "$context/Dockerfile" <<'DOCKER'
FROM ghcr.io/kevinkattakayam/research-paper-navigator@sha256:8be297ad4656121bc694a982964bcb22d7587feb8acfac300f771e89bc5af480 AS approved_runtime
FROM ghcr.io/kevinkattakayam/research-paper-navigator@sha256:52a081053c7691fff5bf583a1afaad7599facc72b74b8818e5a3e6f98e6ffd3d AS approved_guest
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=approved_runtime /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=approved_guest /snapshot /guest-snapshot
COPY wheels /wheels
RUN pip install --no-deps --no-index --no-cache-dir /wheels/*.whl && pip check && rm -r /wheels
COPY navigator navigator
COPY evaluation evaluation
RUN python -c 'import importlib.util; import navigator.render_cloud_staging, navigator.render_demo; assert importlib.util.find_spec("pymupdf") is None'
RUN python -c 'from pathlib import Path; from tempfile import TemporaryDirectory; from navigator.render_demo import load_snapshot; from navigator.store import Corpus; path = TemporaryDirectory(); db = Path(path.name) / "guest.sqlite3"; load_snapshot(Path("/guest-snapshot"), db); Corpus(db).ready()'
DOCKER
if [[ -n "$groq_wheels" ]]; then
    cat >> "$context/Dockerfile" <<'DOCKER'
COPY groq-wheels /groq-wheels
COPY requirements-groq.lock /groq-wheels/
RUN pip install --no-deps --require-hashes --no-index --no-cache-dir --find-links /groq-wheels -r /groq-wheels/requirements-groq.lock \
    && pip check && python -c 'import navigator.cloud_groq_sdk' && rm -r /groq-wheels
DOCKER
fi
printf '%s\n' 'USER 10001:10001' 'EXPOSE 10000' >> "$context/Dockerfile"
case "$profile" in
    fixture)
        printf '%s\n' 'CMD ["python", "-c", "import os; os.environ.update(RPN_CLOUD_GEMINI_FREE_CONFIRMED=\"0\",RPN_CLOUD_GROQ_FREE_CONFIRMED=\"0\"); from navigator.render_cloud_staging import main; main()"]'
        ;;
    qualified)
        printf '%s\n' 'CMD ["python", "-c", "import os; os.environ.update(RPN_CLOUD_OAUTH_PROVIDERS=\"google\",RPN_CLOUD_GUEST_LINK_ENABLED=\"0\",RPN_CLOUD_QUALIFIED_UPLOADS=\"1\",RPN_CLOUD_GEMINI_FREE_CONFIRMED=\"0\",RPN_CLOUD_GROQ_FREE_CONFIRMED=\"0\",RPN_RESEARCH_DESK=\"1\"); from navigator.render_cloud_staging import main; main()"]'
        ;;
    qualified-gemini)
        printf '%s\n' 'CMD ["python", "-c", "import os; os.environ.update(RPN_CLOUD_OAUTH_PROVIDERS=\"google\",RPN_CLOUD_GUEST_LINK_ENABLED=\"0\",RPN_CLOUD_QUALIFIED_UPLOADS=\"1\",RPN_RESEARCH_DESK=\"1\"); from navigator.render_cloud_staging import main; main()"]'
        ;;
esac >> "$context/Dockerfile"
docker build --platform linux/amd64 --network none --tag rpn-render-cloud-staging:local "$context"
