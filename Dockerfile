FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    RPN_DATABASE_PATH=/data/corpus.sqlite3
WORKDIR /app
RUN useradd --system --uid 10001 --no-create-home navigator \
    && install -d -m 700 -o navigator -g navigator /data
COPY --chmod=644 requirements.lock ./
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.lock
COPY navigator/ navigator/
RUN chmod -R a+rX navigator
USER navigator
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "navigator.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--limit-concurrency", "24"]
