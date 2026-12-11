"""The rate converter (pure maths, nothing stored) and offer cards with a side-by-side compare."""

from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.offers import (
    after_accept,
    contracts,
    msa_scan,
    rates,
    runway,
    service,
    start_check,
    terms,
    warm_contacts,
)
from careeros_api.offers.after_accept import AfterAcceptOut
from careeros_api.offers.runway import RunwayOut
from careeros_api.offers.schemas import (
    AcceptIn,
    ContractListOut,
    ContractOut,
    ContractPatch,
    CounterDraftOut,
    ExtensionIn,
    OfferCompareOut,
    OfferIn,
    OfferListOut,
    OfferOut,
    OfferPatch,
    RateConvertIn,
    RateConvertOut,
    ReminderListOut,
    ScanIn,
    ScanOut,
    TermsOut,
    TermsPatch,
)
from careeros_api.platform.errors import ErrorOut, IdempotencyKeyRequiredError
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT
from careeros_api.platform.versions import IfMatch, wanted_version

router = APIRouter(
    prefix="/api/v1",
    tags=["offers"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)


@router.post("/rates/convert", operation_id="convertRate", dependencies=[Depends(signed_in)])
async def convert_rate(body: RateConvertIn) -> RateConvertOut:
    """A rate or salary as a yearly value in salary dollars, and the matching rate for each other
    tax type, at 0, 4 and 8 bench weeks. Every assumption comes back with its label and source.
    Not tax advice: no income tax, state tax or S-corp split."""
    return rates.convert(body)


Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
offers_router = APIRouter(
    prefix="/api/v1/offers",
    tags=["offers"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)


@offers_router.get("", operation_id="listOffers")
async def list_offers(
    request: Request,
    who: Reader,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> OfferListOut:
    """Newest first."""
    return await service.list_offers(
        request.app.state.pool, request.app.state.kek, who, cursor, limit
    )


@offers_router.post("", operation_id="createOffer", status_code=201)
async def create_offer(body: OfferIn, request: Request, who: Writer) -> OfferOut:
    """Keeps a copy of today's converter assumptions, so a later change to the defaults never
    changes this offer's comparison. 404 when application_id or rtr_id is not yours."""
    return await service.create_offer(request.app.state.pool, request.app.state.kek, who, body)


@offers_router.get("/compare", operation_id="compareOffers")
async def compare_offers(
    request: Request, who: Reader, ids: Annotated[list[UUID], Query(min_length=1, max_length=4)]
) -> OfferCompareOut:
    """At most 4 offers side by side: yearly value at 0/4/8 bench weeks, value for the contract
    length, and flags. 422 for more than 4; 404 when one is not yours."""
    return await service.compare(request.app.state.pool, request.app.state.kek, who, ids)


@offers_router.get("/{offer_id}", operation_id="getOffer")
async def get_offer(offer_id: UUID, request: Request, who: Reader) -> OfferOut:
    return await service.get_offer(request.app.state.pool, request.app.state.kek, who, offer_id)


@offers_router.get("/{offer_id}/counter-draft", operation_id="getCounterDraft")
async def get_counter_draft(
    offer_id: UUID,
    request: Request,
    who: Reader,
    ask: Annotated[
        Decimal | None,
        Query(gt=0, le=10_000_000, description="Your own number; else the rules pick one"),
    ] = None,
) -> CounterDraftOut:
    """A draft reply asking for a higher number, from your floors and confirmed stories. Rules
    only; it never mentions another offer; nothing is sent."""
    state = request.app.state
    return await service.counter_draft(state.pool, state.kek, who, offer_id, ask)


@offers_router.patch("/{offer_id}", operation_id="updateOffer")
async def update_offer(offer_id: UUID, body: OfferPatch, request: Request, who: Writer) -> OfferOut:
    return await service.update_offer(
        request.app.state.pool, request.app.state.kek, who, offer_id, body
    )


@offers_router.delete("/{offer_id}", operation_id="deleteOffer", status_code=204)
async def delete_offer(offer_id: UUID, request: Request, who: Writer) -> Response:
    await service.delete_offer(request.app.state.pool, who, offer_id)
    return Response(status_code=204)


# A repeated click with the same key accepts nothing new and gets the same contract.
IdempotencyKey = Annotated[UUID | None, Header(alias="Idempotency-Key")]


@offers_router.post("/{offer_id}/accept", operation_id="acceptOffer", status_code=201)
async def accept_offer(
    offer_id: UUID,
    body: AcceptIn,
    request: Request,
    response: Response,
    who: Writer,
    idempotency_key: IdempotencyKey = None,
) -> ContractOut:
    """Makes the contract (dates and rate copied from the offer) and moves the offer's application
    to accepted. 201 new; 200 with the same contract when this offer was accepted before. Can be
    undone for 30 minutes."""
    if idempotency_key is None:
        raise IdempotencyKeyRequiredError
    # One contract per offer makes a repeat safe whatever the key; the key is only required.
    contract, created = await contracts.accept(request.app.state.pool, who, offer_id, body)
    response.status_code = 201 if created else 200
    return contract


@offers_router.post("/{offer_id}/accept/undo", operation_id="undoAcceptOffer", status_code=204)
async def undo_accept_offer(offer_id: UUID, request: Request, who: Writer) -> Response:
    """Within 30 minutes of accepting: removes the contract and puts the application back to its
    stage before. 409 undo_window_passed after that; 404 when the offer has no contract."""
    await contracts.undo(request.app.state.pool, who, offer_id)
    return Response(status_code=204)


@offers_router.get("/{offer_id}/after-accept", operation_id="getAfterAccept")
async def get_after_accept(offer_id: UUID, request: Request, who: Reader) -> AfterAcceptOut:
    """What to offer once this offer is accepted: pausing autopilot (the person's own click on
    pauseAutopilot) and a withdrawal note draft for each other open application. Changes and
    sends nothing. 404 when the offer is not yours or not accepted."""
    return await after_accept.after_accept(request.app.state.pool, who, offer_id)


contracts_router = APIRouter(
    prefix="/api/v1/contracts",
    tags=["offers"],
    responses={
        422: {"model": ErrorOut},
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
    },
)


@contracts_router.get("", operation_id="listContracts")
async def list_contracts(
    request: Request,
    who: Reader,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
    application_id: Annotated[
        list[UUID] | None,
        Query(max_length=MAX_LIMIT, description="Only the contracts of these applications"),
    ] = None,
) -> ContractListOut:
    """Newest first."""
    return await contracts.list_contracts(
        request.app.state.pool, who, cursor, limit, application_id
    )


@contracts_router.get("/{contract_id}", operation_id="getContract")
async def get_contract(
    contract_id: UUID, request: Request, response: Response, who: Reader
) -> ContractOut:
    found = await contracts.get_contract(request.app.state.pool, who, contract_id)
    return _tagged(response, found)


@contracts_router.patch("/{contract_id}", operation_id="updateContract")
async def update_contract(
    contract_id: UUID,
    body: ContractPatch,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch = None,
) -> ContractOut:
    """Mark it ended, cut early or converted, with an optional reason. If-Match (optional for now):
    an older version gives 409 conflict."""
    changed = await contracts.update(
        request.app.state.pool, who, contract_id, body, wanted_version(if_match)
    )
    return _tagged(response, changed)


@contracts_router.post("/{contract_id}/extensions", operation_id="extendContract", status_code=201)
async def extend_contract(
    contract_id: UUID,
    body: ExtensionIn,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch = None,
) -> ContractOut:
    """A new end date (later than the current one), and a new rate when it changes. Each extension
    is kept as its own row. 422 when the contract has ended or the date is not later. If-Match
    (optional for now): an older version gives 409 conflict."""
    changed = await contracts.extend(
        request.app.state.pool, who, contract_id, body, wanted_version(if_match)
    )
    return _tagged(response, changed)


@contracts_router.get("/{contract_id}/warm-contacts", operation_id="getWarmContacts")
async def get_warm_contacts(
    contract_id: UUID, request: Request, who: Reader
) -> warm_contacts.WarmContactsOut:
    """Vendors and clients who helped you before, to tell them you are free again: the most
    recent good contact first (RTR signed, reply, interview, offer, this contract), at most 10. For
    4 to 6 weeks before the end; readable any time before it. Read only: nothing is sent."""
    return await warm_contacts.warm_contacts(request.app.state.pool, who, contract_id)


@contracts_router.get("/{contract_id}/runway", operation_id="getContractRunway")
async def get_contract_runway(contract_id: UUID, request: Request, who: Reader) -> RunwayOut:
    """Weeks left and a week-by-week plan to line up the next contract, from fixed rules. With no
    end date it asks for one; for an ended contract it has no steps. Read only."""
    return await runway.runway(request.app.state.pool, who, contract_id)


@contracts_router.put("/start-check", operation_id="putStartCheckSwitch")
async def put_start_check_switch(
    body: start_check.StartCheckSwitchIn, request: Request, who: Writer
) -> start_check.StartCheckSwitchOut:
    """Your one switch for the start check on every contract. On by default; off hides the
    checklist, the quiet marks and the vendors to keep warm."""
    return await start_check.switch(request.app.state.pool, who, body.on)


@contracts_router.get("/{contract_id}/start-check", operation_id="getContractStartCheck")
async def get_contract_start_check(
    contract_id: UUID, request: Request, who: Reader
) -> start_check.StartCheckOut:
    """From the accept until the first approved timesheet: 4 start steps (each quiet after 5 days
    with no tick on this contract) and at most 3 vendors who answered most recently, to keep warm.
    After the first approved timesheet, for an ended contract, or with the switch off, active is
    false and both lists are empty. Read only: nothing is sent."""
    return await start_check.get(request.app.state.pool, who, contract_id)


@contracts_router.put("/{contract_id}/start-check/{step}", operation_id="tickContractStartStep")
async def tick_contract_start_step(
    contract_id: UUID, step: start_check.Step, request: Request, who: Writer
) -> start_check.StartCheckOut:
    """Tick one step; a second tick keeps the first time."""
    return await start_check.mark(request.app.state.pool, who, contract_id, step, True)


@contracts_router.delete(
    "/{contract_id}/start-check/{step}", operation_id="untickContractStartStep"
)
async def untick_contract_start_step(
    contract_id: UUID, step: start_check.Step, request: Request, who: Writer
) -> start_check.StartCheckOut:
    return await start_check.mark(request.app.state.pool, who, contract_id, step, False)


reminders_router = APIRouter(
    prefix="/api/v1/reminders",
    tags=["offers"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)


@reminders_router.get("", operation_id="listReminders")
async def list_reminders(
    request: Request,
    who: Reader,
    before: Annotated[date | None, Query(description="Default: 60 days from today")] = None,
) -> ReminderListOut:
    """Contract-end reminders from today up to `before`: 60, 45 and 30 days before each running
    contract's end date and on the last day, soonest first. "Today" is the UTC date until people
    have a time zone, so for Chicago a day turns over at 6 pm local time."""
    return await contracts.reminders(request.app.state.pool, who, before)


@contracts_router.post(
    "/scan", operation_id="scanContractText", dependencies=[Depends(signed_in_write)]
)
async def scan_contract_text(body: ScanIn) -> ScanOut:
    """Finds risky words (pay-when-paid, net 60, non-solicit, non-compete, liquidated damages,
    right-to-hire fee, auto-renew, notice) in pasted text. Highlights only, not legal advice; fixed
    word lists, no AI; the text is not stored."""
    return msa_scan.scan(body.text)


@contracts_router.get("/{contract_id}/terms", operation_id="getContractTerms")
async def get_contract_terms(contract_id: UUID, request: Request, who: Reader) -> TermsOut:
    """The term checklist for this contract: 11 items, each with what to look for and its state."""
    return await terms.get_terms(request.app.state.pool, who, contract_id)


@contracts_router.patch("/{contract_id}/terms", operation_id="updateContractTerms")
async def update_contract_terms(
    contract_id: UUID,
    body: TermsPatch,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch = None,
) -> TermsOut:
    """Set the state of one or more items; the others stay as they were. If-Match is the
    contract's version (optional for now): an older one gives 409 conflict."""
    changed = await terms.update_terms(
        request.app.state.pool, who, contract_id, body, wanted_version(if_match)
    )
    return _tagged(response, changed)


def _tagged[T: (ContractOut, TermsOut)](response: Response, answer: T) -> T:
    """The version as an ETag, to send back as If-Match with the next change."""
    response.headers["ETag"] = f'"{answer.version}"'
    return answer
