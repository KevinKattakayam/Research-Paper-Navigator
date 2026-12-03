#!/usr/bin/env bash
# Package only the cloud fixture application. This does not upload or deploy it.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
wheels=$(realpath "${1:?Pass the reviewed PDFium and Pillow wheel directory}")
context=$(mktemp -d)
trap 'rm -rf -- "$context"' EXIT
mkdir -p "$context"/{evaluation,wheels,navigator/web/cloud_assets}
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
cp navigator/{__init__,cloud_auth,cloud_discovery,cloud_errors,cloud_gemini,cloud_ingestion,cloud_pdf_storage,cloud_web,cloud_workspaces}.py "$context/navigator/"
cp navigator/{discovery,discovery_http,evidence_text,gemini_provider,impact_schema,literature_schema,pdf_confinement,pdf_types}.py "$context/navigator/"
cp navigator/{private_pdf_delivery,providers,render_cloud_staging,report_schema,retrieval,store,workflow_schema}.py "$context/navigator/"
cp evaluation/{pdfium_probe,synthetic_pdf}.py "$context/evaluation/"
cp navigator/web/{cloud,cloud_landing}.html "$context/navigator/web/"
cp navigator/web/cloud_assets/{workspace.js,workspace.css,preview.webp} "$context/navigator/web/cloud_assets/"
cat > "$context/Dockerfile" <<'DOCKER'
FROM ghcr.io/kevinkattakayam/research-paper-navigator@sha256:8be297ad4656121bc694a982964bcb22d7587feb8acfac300f771e89bc5af480 AS approved_runtime
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=approved_runtime /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY wheels /wheels
RUN pip install --no-deps --no-index --no-cache-dir /wheels/*.whl && pip check && rm -r /wheels
COPY navigator navigator
COPY evaluation evaluation
RUN python -c 'import importlib.util; import navigator.render_cloud_staging; assert importlib.util.find_spec("pymupdf") is None'
USER 10001:10001
EXPOSE 10000
CMD ["python", "-m", "navigator.render_cloud_staging"]
DOCKER
docker build --platform linux/amd64 --network none --tag rpn-render-cloud-staging:local "$context"
