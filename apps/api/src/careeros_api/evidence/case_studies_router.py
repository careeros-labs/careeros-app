"""Case studies: /api/v1/case-studies."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.evidence import case_studies
from careeros_api.evidence.schemas import (
    CaseStudyIn,
    CaseStudyListOut,
    CaseStudyOut,
    CaseStudyPatch,
)
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.versions import IfMatch, wanted_version

router = APIRouter(
    prefix="/api/v1/case-studies",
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


@router.get("", operation_id="listCaseStudies")
async def list_case_studies(request: Request, who: Reader) -> CaseStudyListOut:
    return await case_studies.list_case_studies(request.app.state.pool, request.app.state.kek, who)


@router.post("", operation_id="createCaseStudy", status_code=201)
async def create_case_study(body: CaseStudyIn, request: Request, who: Writer) -> CaseStudyOut:
    """Built from your own confirmed stories (422 evidence_not_confirmed otherwise); empty parts
    are filled from them."""
    return await case_studies.create(request.app.state.pool, request.app.state.kek, who, body)


@router.patch("/{case_study_id}", operation_id="updateCaseStudy")
async def update_case_study(
    case_study_id: UUID,
    body: CaseStudyPatch,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch = None,
) -> CaseStudyOut:
    """Edit any part. An older If-Match gives 409."""
    changed = await case_studies.update(
        request.app.state.pool,
        request.app.state.kek,
        who,
        case_study_id,
        body,
        wanted_version(if_match),
    )
    response.headers["ETag"] = f'"{changed.version}"'
    return changed


@router.delete("/{case_study_id}", operation_id="deleteCaseStudy", status_code=204)
async def delete_case_study(case_study_id: UUID, request: Request, who: Writer) -> Response:
    await case_studies.delete(request.app.state.pool, who, case_study_id)
    return Response(status_code=204)
