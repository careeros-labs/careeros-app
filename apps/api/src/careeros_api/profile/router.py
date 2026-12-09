from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, UploadFile

from careeros_api.identity import Principal, signed_in, signed_in_or_token, signed_in_write
from careeros_api.platform.errors import ErrorOut, PayloadTooLargeError
from careeros_api.profile import service
from careeros_api.profile.resume_text import MAX_UPLOAD
from careeros_api.profile.schemas import (
    ContactDetails,
    FillSnapshot,
    Preferences,
    ProfileIn,
    ProfileOut,
    ResumeLinesOut,
    ResumeOut,
    SkillIn,
    SkillsOut,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["profile"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        413: {"model": ErrorOut},
        415: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
Filler = Annotated[Principal, Depends(signed_in_or_token("fill:read"))]


@router.get("/profiles", operation_id="listProfiles")
async def list_profiles(request: Request, who: Reader) -> list[ProfileOut]:
    return await service.list_profiles(request.app.state.pool, who)


@router.post("/profiles", operation_id="createProfile", status_code=201)
async def create_profile(body: ProfileIn, request: Request, who: Writer) -> ProfileOut:
    return await service.create_profile(request.app.state.pool, who, body.name)


@router.patch("/profiles/{profile_id}", operation_id="updateProfile")
async def update_profile(
    profile_id: UUID, body: ProfileIn, request: Request, who: Writer
) -> ProfileOut:
    return await service.rename_profile(request.app.state.pool, who, profile_id, body.name)


@router.get("/profiles/{profile_id}/preferences", operation_id="getPreferences")
async def get_preferences(request: Request, who: Reader, profile_id: UUID) -> Preferences:
    return await service.get_preferences(
        request.app.state.pool, request.app.state.kek, who, profile_id
    )


@router.put("/profiles/{profile_id}/preferences", operation_id="putPreferences")
async def put_preferences(
    profile_id: UUID, body: Preferences, request: Request, who: Writer
) -> Preferences:
    return await service.put_preferences(
        request.app.state.pool, request.app.state.kek, who, profile_id, body
    )


@router.get("/profiles/{profile_id}/contact", operation_id="getContact")
async def get_contact(request: Request, who: Reader, profile_id: UUID) -> ContactDetails:
    return await service.get_contact(request.app.state.pool, request.app.state.kek, who, profile_id)


@router.put("/profiles/{profile_id}/contact", operation_id="putContact")
async def put_contact(
    profile_id: UUID, body: ContactDetails, request: Request, who: Writer
) -> ContactDetails:
    """A phone number needs phone_consent true in the same request; phone null deletes every
    earlier phone version. Links: public http(s); linkedin_url on linkedin.com, github_url on
    github.com."""
    return await service.put_contact(
        request.app.state.pool, request.app.state.kek, who, profile_id, body
    )


@router.post("/profiles/default/skills", operation_id="addSkill")
async def add_skill(body: SkillIn, request: Request, who: Writer) -> SkillsOut:
    """Adds one skill to your default profile ("I have this" on a job). A skill already there,
    in any letter case, changes nothing. 404 when you have no profile yet; 422 at 100 skills."""
    skills = await service.add_skill(request.app.state.pool, request.app.state.kek, who, body.skill)
    return SkillsOut(skills=skills)


@router.get("/profiles/default/fill-snapshot", operation_id="getFillSnapshot")
async def get_fill_snapshot(request: Request, response: Response, who: Filler) -> FillSnapshot:
    """What the browser extension may fill, from the default profile; null when unknown. Cookie
    session, or `Authorization: Bearer` with scope fill:read."""
    response.headers["Cache-Control"] = "no-store"
    return await service.fill_snapshot(request.app.state.pool, request.app.state.kek, who)


@router.post("/resumes", operation_id="uploadResume", status_code=201)
async def upload_resume(
    file: UploadFile, request: Request, response: Response, who: Writer
) -> ResumeOut:
    """PDF or DOCX up to 10 MB. 201 for a new file; 200 when the same file was uploaded before."""
    body = await file.read(MAX_UPLOAD + 1)
    if len(body) > MAX_UPLOAD:
        raise PayloadTooLargeError(limit=MAX_UPLOAD)
    resume, created = await service.upload_resume(
        request.app.state.pool, request.app.state.kek, who, file.filename or "resume", body
    )
    response.status_code = 201 if created else 200
    return resume


@router.get("/resumes", operation_id="listResumes")
async def list_resumes(request: Request, who: Reader) -> list[ResumeOut]:
    return await service.list_resumes(request.app.state.pool, who)


@router.get("/resumes/{resume_id}/lines", operation_id="getResumeLines")
async def get_resume_lines(request: Request, who: Reader, resume_id: UUID) -> ResumeLinesOut:
    return await service.resume_lines(request.app.state.pool, request.app.state.kek, who, resume_id)
