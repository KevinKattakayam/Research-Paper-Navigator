"""Scoped report composition, preview, review, and download routes."""

from fastapi import APIRouter
from fastapi.responses import Response

from navigator import reports


def router(corpus):
    api = APIRouter(prefix="/api/reports")

    @api.get("/templates")
    def templates():
        return {"templates": reports.TEMPLATES, "sections": reports.SECTIONS, "artifact_kinds": reports.ARTIFACTS}

    @api.post("/history")
    def history(scope: reports.Scope):
        return reports.history(corpus, scope.paper_ids)

    @api.post("", status_code=201)
    def create(draft: reports.ReportDraft):
        return reports.save(corpus, draft)

    @api.post("/{identity}/preview")
    def preview(identity: reports.RunID, scope: reports.Scope):
        return reports.inspect(corpus, identity, scope.paper_ids)

    @api.post("/{identity}/review")
    def review(identity: reports.RunID, request: reports.Review):
        return reports.review(corpus, identity, request)

    @api.post("/{identity}/export/{kind}")
    def export(identity: reports.RunID, kind: reports.Format, scope: reports.Scope):
        report = reports.inspect(corpus, identity, scope.paper_ids)
        data, media = reports.export(report, kind)
        return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="research-report.{kind}"'})

    return api
