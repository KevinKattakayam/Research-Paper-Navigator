"""HTTP routes for persistent reviews in the trusted local workspace."""

from typing import Literal

from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse

from navigator import literature
from navigator.auth import ACTOR


def domain_error(status):
    async def handle(_request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=status)
    return handle


def router(corpus, discovery_service):
    api = APIRouter(prefix="/api/research/literature")

    @api.get("")
    def list_reviews():
        return literature.listing(corpus)

    @api.post("", status_code=201)
    def create_review(protocol: literature.Protocol):
        return literature.create(corpus, protocol)

    @api.get("/{review_id}")
    def get_review(review_id: literature.Key, format: Literal["json", "csv"] = "json"):
        review = literature.detail(corpus, review_id)
        if format == "csv":
            return Response(literature.csv_export(review), media_type="text/csv",
                            headers={"Content-Disposition": 'attachment; filename="literature-review.csv"'})
        return review

    @api.post("/{review_id}/protocol", status_code=201)
    def revise_protocol(review_id: literature.Key, request: literature.Revision):
        return literature.revise(corpus, review_id, request)

    @api.post("/{review_id}/search", status_code=201)
    def search(review_id: literature.Key, request: literature.Search):
        return literature.search(corpus, discovery_service(), review_id, request)

    @api.post("/{review_id}/collect", status_code=201)
    def collect(review_id: literature.Key, request: literature.Collect):
        return literature.collect(corpus, review_id, request)

    @api.post("/{review_id}/papers", status_code=201)
    def add_papers(review_id: literature.Key, request: literature.LocalPapers):
        literature.add_local(corpus, review_id, request)
        return {"status": "collected"}

    @api.post("/{review_id}/candidates/{candidate_id}/attach", status_code=201)
    def attach_paper(review_id: literature.Key, candidate_id: literature.Key, request: literature.Attach):
        literature.attach(corpus, review_id, candidate_id, request)
        return {"status": "linked"}

    @api.post("/{review_id}/candidates/{candidate_id}/import", status_code=202)
    def import_preprint(review_id: literature.Key, candidate_id: literature.Key, request: literature.Import):
        result = literature.queue_import(corpus, discovery_service(), review_id, candidate_id, request)
        return {key: result[key] for key in ("id", "status", "paper_id")}

    @api.post("/{review_id}/candidates/{candidate_id}/link-import", status_code=201)
    def link_preprint(review_id: literature.Key, candidate_id: literature.Key, request: literature.ProtocolUse):
        literature.link_import(corpus, review_id, candidate_id, request)
        return {"status": "linked"}

    @api.get("/{review_id}/candidates/{candidate_id}/history")
    def screening_history(review_id: literature.Key, candidate_id: literature.Key):
        return literature.history(corpus, review_id, candidate_id)

    @api.post("/{review_id}/candidates/{candidate_id}/screen", status_code=201)
    def screen(review_id: literature.Key, candidate_id: literature.Key, request: literature.Screening):
        return literature.screen(corpus, review_id, candidate_id, request, reviewer=ACTOR.get() or "local_researcher")

    @api.post("/{review_id}/candidates/{candidate_id}/extract", status_code=201)
    def extract(review_id: literature.Key, candidate_id: literature.Key, request: literature.Extraction):
        return literature.extract(corpus, review_id, candidate_id, request)

    @api.post("/{review_id}/synthesis", status_code=201)
    def synthesize(review_id: literature.Key, request: literature.Synthesis):
        return literature.synthesize(corpus, review_id, request)

    return api
