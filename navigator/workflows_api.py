"""HTTP routes for scoped research workflow execution."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from navigator.workflows import Action, Definition, RunID, Scope


def router(queue, *, offline_only=False):
    api = APIRouter(prefix="/api/workflows")

    @api.get("/templates")
    def templates():
        return queue.capabilities()

    @api.post("/history")
    def history(scope: Scope, limit: int = Query(20, ge=1, le=40), offset: int = Query(0, ge=0, le=1000)):
        return queue.history(scope.paper_ids, limit, offset)

    @api.post("", status_code=201)
    def create(request: Definition):
        if offline_only and request.refine_with_api:
            raise HTTPException(422, "External refinement is disabled in hosted workspaces.")
        return queue.create(request)

    @api.post("/{identity}/inspect")
    def inspect(identity: RunID, scope: Scope):
        return queue.inspect(identity, scope.paper_ids)

    @api.post("/{identity}/{verb}")
    def action(identity: RunID, verb: Literal["start", "approve", "pause", "resume", "cancel"], request: Action):
        return queue.action(identity, verb, request)

    return api
