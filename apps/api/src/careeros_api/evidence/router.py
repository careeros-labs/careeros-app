"""The evidence bank: /api/v1/evidence."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.evidence import importer, interview, service
from careeros_api.evidence.schemas import (
    EvidenceIn,
    EvidenceInterviewIn,
    EvidenceInterviewOut,
    EvidenceListOut,
    EvidenceOut,
    EvidencePatch,
    ImportOut,
)
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.versions import IfMatch, wanted_version

router = APIRouter(
    prefix="/api/v1/evidence",
    tags=["evidence"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listEvidence")
async def list_evidence(request: Request, who: Reader) -> EvidenceListOut:
    """Your stories, the proof level of each skill, and how many drafts wait for your OK."""
    return await service.list_evidence(request.app.state.pool, request.app.state.kek, who)


@router.post("", operation_id="createEvidence", status_code=201)
async def create_evidence(body: EvidenceIn, request: Request, who: Writer) -> EvidenceOut:
    """A story you type is your own words, so it counts as confirmed. 422 without what you did."""
    return await service.create(request.app.state.pool, request.app.state.kek, who, body)


@router.patch("/{evidence_id}", operation_id="updateEvidence")
async def update_evidence(
    evidence_id: UUID,
    body: EvidencePatch,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch = None,
) -> EvidenceOut:
    """Edit the story, or confirm a draft with verified true. An older If-Match gives 409."""
    changed = await service.update(
        request.app.state.pool,
        request.app.state.kek,
        who,
        evidence_id,
        body,
        wanted_version(if_match),
    )
    response.headers["ETag"] = f'"{changed.version}"'
    return changed


@router.delete("/{evidence_id}", operation_id="deleteEvidence", status_code=204)
async def delete_evidence(evidence_id: UUID, request: Request, who: Writer) -> Response:
    await service.delete(request.app.state.pool, who, evidence_id)
    return Response(status_code=204)


@router.post("/import-resume", operation_id="importEvidenceFromResume")
async def import_from_resume(request: Request, who: Writer) -> ImportOut:
    """Bullets under each dated role of your newest resume become DRAFTS with that employer. None
    counts until you confirm it; lines you already have are not added again."""
    return ImportOut(
        **await importer.import_resume(request.app.state.pool, request.app.state.kek, who)
    )


@router.get("/interview", operation_id="getEvidenceInterview")
async def get_interview(request: Request, who: Reader) -> EvidenceInterviewOut:
    """CO-EVD-04: up to 5 skills your matching jobs need that no confirmed story proves yet, and
    the questions (3 required, 2 optional)."""
    return await interview.skills_to_prove(request.app.state.pool, request.app.state.kek, who)


@router.post("/interview", operation_id="answerEvidenceInterview", status_code=201)
async def answer_interview(body: EvidenceInterviewIn, request: Request, who: Writer) -> EvidenceOut:
    """Your answers become a DRAFT story about that skill; it counts once you confirm it."""
    return await interview.answer(request.app.state.pool, request.app.state.kek, who, body)
