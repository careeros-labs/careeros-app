from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request, Response, UploadFile

from careeros_api.identity import (
    Principal,
    signed_in,
    signed_in_or_token,
    signed_in_write,
    signed_in_write_or_token,
)
from careeros_api.platform.errors import ErrorOut, PayloadTooLargeError
from careeros_api.platform.versions import IfMatch, wanted_version
from careeros_api.profile import background_check, honesty, imports, service
from careeros_api.profile.resume_text import MAX_UPLOAD
from careeros_api.profile.schemas import (
    AnswerIn,
    AnswerListOut,
    AnswerOut,
    AnswerSuggestIn,
    AnswerSuggestOut,
    BackgroundCheckSheetOut,
    ContactDetails,
    EeoPolicy,
    EngagementIn,
    FillSnapshot,
    LegalReconfirmOut,
    MatchIn,
    MatchOut,
    Preferences,
    ProfileIn,
    ProfileOut,
    ResumeDateChecksOut,
    ResumeEngagementOut,
    ResumeEngagementsOut,
    ResumeLinesOut,
    ResumeOut,
    ResumeWarning,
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
# POST: cookie + CSRF, or the extension's fill:read token.
FillerPost = Annotated[Principal, Depends(signed_in_write_or_token("fill:read"))]
AnswerKey = Annotated[str, Path(max_length=56, pattern=r"^[a-z][a-z0-9_]*$")]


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


@router.post("/profiles/{profile_id}/default", operation_id="makeDefaultProfile")
async def make_default_profile(profile_id: UUID, request: Request, who: Writer) -> ProfileOut:
    """CO-PROF-04: this profile becomes your one default (forms, matching and the extension use
    it); your earlier default stays as it is, only no longer the default. 404 for anyone else's."""
    return await service.make_default(request.app.state.pool, who, profile_id)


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


@router.get("/profiles/{profile_id}/eeo-policy", operation_id="getEeoPolicy")
async def get_eeo_policy(request: Request, who: Reader, profile_id: UUID) -> EeoPolicy:
    return await service.get_eeo_policy(
        request.app.state.pool, request.app.state.kek, who, profile_id
    )


@router.put("/profiles/{profile_id}/eeo-policy", operation_id="putEeoPolicy")
async def put_eeo_policy(
    profile_id: UUID, body: EeoPolicy, request: Request, who: Writer
) -> EeoPolicy:
    """CO-ANS-05: always_decline (default), use_my_answers or ask_me_each_time. EEO answers are
    voluntary and never used for matching, ranking or AI."""
    return await service.put_eeo_policy(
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


@router.get(
    "/profiles/default/fill-resume",
    operation_id="getFillResume",
    response_class=Response,
    responses={
        200: {
            "description": "The person's newest resume file, as uploaded",
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        },
    },
)
async def get_fill_resume(request: Request, who: Filler) -> Response:
    """CO-APP-02: the file the browser extension attaches on a job form, read on the Fill click
    and never kept. 404 when no resume is uploaded. Cookie session, or Bearer fill:read."""
    name, content_type, content = await service.fill_resume(
        request.app.state.pool, request.app.state.kek, who
    )
    return Response(
        content,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{_header_name(name)}"',
            "Cache-Control": "no-store",
        },
    )


def _header_name(name: str) -> str:
    """The upload's own name, safe in a header: quotes, backslashes, control and non-ASCII
    characters become "_" (a name is the person's text)."""
    safe = "".join(c if " " <= c < "\x7f" and c not in '"\\' else "_" for c in name)
    # Nothing left but "_" and spaces: a name made of control characters only.
    return safe if safe.strip("_ ") else "resume"


@router.get("/profiles/{profile_id}/answers", operation_id="listAnswers")
async def list_answers(
    profile_id: UUID, request: Request, response: Response, who: Reader
) -> AnswerListOut:
    """The person's saved answers, by key. Cookie session only: the extension never reads the
    whole bank, it asks matchAnswers for one form's questions."""
    response.headers["Cache-Control"] = "no-store"
    return await service.list_answers(
        request.app.state.pool, request.app.state.kek, who, profile_id
    )


@router.put("/profiles/{profile_id}/answers/{key}", operation_id="putAnswer")
async def put_answer(
    profile_id: UUID, key: AnswerKey, body: AnswerIn, request: Request, who: Writer
) -> AnswerOut:
    """Saves the person's own answer for one key. Keys: authorized_to_work (in the United States),
    sponsorship (now or in the future), sponsorship_now, sponsorship_future, us_citizen, over_18,
    relocate (yes_no); years_with_<skill> (number, e.g. years_with_python, years_with_c_plus_plus);
    security_clearance, eeo_gender, eeo_race, eeo_hispanic, eeo_veteran, eeo_protected_veteran,
    eeo_disability, notice_period, start_date, salary_expectation, desired_rate (text). Any other
    key is 422. Cookie + CSRF only."""
    return await service.put_answer(
        request.app.state.pool, request.app.state.kek, who, profile_id, key, body
    )


@router.delete("/profiles/{profile_id}/answers/{key}", operation_id="deleteAnswer", status_code=204)
async def delete_answer(profile_id: UUID, key: AnswerKey, request: Request, who: Writer) -> None:
    """Deletes the answer and every earlier version of it. Cookie + CSRF only."""
    await service.delete_answer(request.app.state.pool, who, profile_id, key)


@router.post("/answers/suggest", operation_id="suggestAnswerKey")
async def suggest_answer_key(
    body: AnswerSuggestIn, request: Request, who: FillerPost
) -> AnswerSuggestOut:
    """CO-PROF-10: where a typed answer would be saved if the person says yes to "Save this
    answer?" (save it with putAnswer under `key`). Never saves; null key for a legal question."""
    return await service.suggest_answer(request.app.state.pool, who, body)


@router.post("/answers/match", operation_id="matchAnswers")
async def match_answers(
    body: MatchIn, request: Request, response: Response, who: FillerPost
) -> MatchOut:
    """For each form question, the default profile's saved answer, or needs_answer: never a
    guessed or generated one. A legal or work-status question is matched only on an exact
    wording; a choice field is filled only with the option equal to the saved answer. Cookie +
    CSRF, or `Authorization: Bearer` with scope fill:read."""
    response.headers["Cache-Control"] = "no-store"
    return await service.match_answers(
        request.app.state.pool, request.app.state.kek, who, body.questions, body.job_id
    )


@router.post(
    "/profiles/{profile_id}/imports",
    operation_id="importProfileFacts",
    responses={413: {"model": ErrorOut}, 415: {"model": ErrorOut}},
)
async def import_profile_facts(
    profile_id: UUID, file: UploadFile, request: Request, who: Writer
) -> imports.ProfileImportResultOut:
    """A LinkedIn data-export .zip (Positions, Education, Skills, Certifications) or a JSON Resume
    .json file (also Reactive Resume's export), read through one mapping into unverified profile
    facts, sealed with your key. Nothing is used until you confirm an item. An item holding a
    private number (SSN, account...) is skipped; each list keeps its first 50 items. 415 for
    other files, 413 over 50 MB."""
    state = request.app.state
    body = await file.read(imports.MAX_ZIP + 1)
    return await imports.import_file(
        state.pool, state.kek, who, profile_id, file.filename or "", body
    )


@router.get("/profiles/{profile_id}/imports", operation_id="listProfileImports")
async def list_profile_imports(
    profile_id: UUID, request: Request, who: Reader
) -> imports.ProfileImportsOut:
    state = request.app.state
    return await imports.list_imports(state.pool, state.kek, who, profile_id)


@router.post(
    "/profiles/{profile_id}/imports/{kind}/{index}/confirm", operation_id="confirmProfileImport"
)
async def confirm_profile_import(
    profile_id: UUID,
    kind: imports.Kind,
    index: Annotated[int, Path(ge=0, le=49)],
    request: Request,
    who: Writer,
) -> imports.ProfileImportsOut:
    """You checked this imported item: it becomes verified and may feed tailoring and export."""
    state = request.app.state
    return await imports.confirm_item(state.pool, state.kek, who, profile_id, kind, index)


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


@router.get("/resumes/warnings", operation_id="listResumeWarnings")
async def list_resume_warnings(request: Request, who: Reader) -> list[ResumeWarning]:
    """Hidden text in the person's newest upload, and dates in it that differ from their approved
    versions. Only warnings: nothing is changed or blocked; a fixed upload clears them."""
    return await honesty.resume_warnings(request.app.state.pool, request.app.state.kek, who)


@router.get("/resumes/date-checks", operation_id="listResumeDateChecks")
async def list_resume_date_checks(request: Request, who: Reader) -> ResumeDateChecksOut:
    """Job dates on the newest upload worth a second look: an end before its start, a date after
    this month, years with no month, jobs that overlap, and long breaks. Read by code from the
    dates as written; only notes for the person, nothing is changed or sent."""
    return await honesty.resume_date_checks(request.app.state.pool, request.app.state.kek, who)


@router.get("/resumes/background-check-sheet", operation_id="getBackgroundCheckSheet")
async def get_background_check_sheet(request: Request, who: Reader) -> BackgroundCheckSheetOut:
    """Each job on the newest upload as a background-check form asks for it: dates, role, client,
    vendor and who paid you (employer of record; their HR verifies the job), each with the line it
    came from. Only your own data, re-ordered; nothing is guessed, stored or fetched."""
    state = request.app.state
    return await background_check.sheet(state.pool, state.kek, who)


@router.post("/me/legal/confirm", operation_id="confirmLegalCore")
async def confirm_legal_core(request: Request, who: Writer) -> LegalReconfirmOut:
    """One tap "still true" for the default profile's legal answers and work status (CO-ANS-09):
    fillers use them again for 90 days. 404 without a profile."""
    state = request.app.state
    return await service.confirm_legal_core(state.pool, state.kek, who)


@router.get("/resumes/{resume_id}/lines", operation_id="getResumeLines")
async def get_resume_lines(request: Request, who: Reader, resume_id: UUID) -> ResumeLinesOut:
    return await service.resume_lines(request.app.state.pool, request.app.state.kek, who, resume_id)


@router.get("/resumes/{resume_id}/engagements", operation_id="getResumeEngagements")
async def get_resume_engagements(
    request: Request, who: Reader, resume_id: UUID
) -> ResumeEngagementsOut:
    """Contractor fields per experience entry (employer of record, client, vendor, implementation
    partner, tax type, Environment tools), each cited by line; drafts for the person to confirm."""
    state = request.app.state
    return await service.resume_engagements(state.pool, state.kek, who, resume_id)


@router.put(
    "/resumes/{resume_id}/engagements/{line}",
    operation_id="confirmResumeEngagement",
    responses={409: {"model": ErrorOut}},
)
async def confirm_resume_engagement(
    request: Request,
    who: Writer,
    resume_id: UUID,
    line: Annotated[int, Path(ge=1)],
    body: EngagementIn,
    if_match: IfMatch = None,
) -> ResumeEngagementOut:
    """Confirms or fixes one entry's contractor fields (the entry that starts at `line`). Typed
    values are the person's own; a value holding a sensitive number is refused. If-Match (the
    confirmed version you loaded) gives 409 when it is old, so two tabs never overwrite."""
    state = request.app.state
    return await service.confirm_engagement(
        state.pool, state.kek, who, resume_id, line, body, wanted_version(if_match)
    )
