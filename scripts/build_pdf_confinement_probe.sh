#!/usr/bin/env bash
# Build with reviewed wheel files and an authored synthetic fixture only.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
wheels=$(realpath "${1:?Pass the reviewed wheel directory}")
context=$(mktemp -d)
trap 'rm -rf -- "$context"' EXIT
mkdir "$context/navigator" "$context/evaluation" "$context/wheels"
(
    cd "$wheels"
    sha256sum -c <<'CHECKSUMS'
dc31aea5b0fb9fefc9b537a65f4113980b2c40798445736a7e6565bc85161e37  pypdfium2-5.15.2-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
42d63be3af4f9b951b199b0a9d23365d37ab14687e6d77b74940432c8515c4ca  pillow-13.0.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
CHECKSUMS
    cp pypdfium2-5.15.2-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl \
       pillow-13.0.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl "$context/wheels/"
)
cp "$root/navigator/pdf_confinement.py" "$context/navigator/"
cp "$root/evaluation/"{render_pdf_confinement,pdfium_probe}.py "$context/evaluation/"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$root" python3 - "$context/fixture.pdf" <<'PYCODE'
import sys
from pathlib import Path

from evaluation.synthetic_pdf import synthetic_pdf

Path(sys.argv[1]).write_bytes(synthetic_pdf())
PYCODE
cat > "$context/Dockerfile" <<'DOCKER'
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY wheels /wheels
RUN pip install --no-deps --no-index --no-cache-dir /wheels/*.whl && pip check && rm -r /wheels
COPY navigator navigator
COPY evaluation evaluation
COPY fixture.pdf .
USER 10001:10001
EXPOSE 10000
CMD ["python", "-m", "evaluation.render_pdf_confinement"]
DOCKER
docker build --platform linux/amd64 --network none --tag rpn-render-pdf-probe:local "$context"
