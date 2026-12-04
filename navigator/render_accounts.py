"""Start the private-workspace release without a PDF worker or admin key."""

import os

import uvicorn

from navigator.cloud_web import workspace_release_app


def main():
    uvicorn.run(workspace_release_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
                proxy_headers=False, access_log=False, limit_concurrency=16,
                timeout_keep_alive=5, timeout_graceful_shutdown=10)


if __name__ == "__main__":
    main()
