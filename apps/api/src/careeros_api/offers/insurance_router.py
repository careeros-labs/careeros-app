"""Insurance for C2C work: the policies a person holds (certificates of insurance) and what each
contract requires. The contract exists so the web app can be built against it; every call answers
501 until the tracker behind it is built."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.offers.insurance_schemas import (
    ContractInsuranceOut,
    PolicyIn,
    PolicyListOut,
    PolicyOut,
    PolicyPatch,
    RequirementIn,
)
from careeros_api.platform.errors import ErrorOut, NotBuiltError

_RESPONSES: dict[int | str, dict[str, object]] = {
    code: {"model": ErrorOut} for code in (401, 403, 404, 409, 422, 501)
}
policies_router = APIRouter(
    prefix="/api/v1/insurance/policies", tags=["offers"], responses=_RESPONSES
)
requirements_router = APIRouter(prefix="/api/v1/contracts", tags=["offers"], responses=_RESPONSES)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@policies_router.get("", operation_id="listPolicies")
async def list_policies(who: Reader) -> PolicyListOut:
    raise NotBuiltError


@policies_router.post("", operation_id="createPolicy", status_code=201)
async def create_policy(body: PolicyIn, who: Writer) -> PolicyOut:
    """The policy number is stored sealed with your own key."""
    raise NotBuiltError


@policies_router.patch("/{policy_id}", operation_id="updatePolicy")
async def update_policy(policy_id: UUID, body: PolicyPatch, who: Writer) -> PolicyOut:
    raise NotBuiltError


@policies_router.delete("/{policy_id}", operation_id="deletePolicy", status_code=204)
async def delete_policy(policy_id: UUID, who: Writer) -> Response:
    raise NotBuiltError


@requirements_router.get("/{contract_id}/insurance", operation_id="getContractInsurance")
async def get_contract_insurance(contract_id: UUID, who: Reader) -> ContractInsuranceOut:
    """Each insurance the contract requires, with your best matching policy and a status:
    missing, too_low (your cover is below the minimum), expired, expiring (30 days) or ok."""
    raise NotBuiltError


@requirements_router.post(
    "/{contract_id}/insurance", operation_id="addContractInsurance", status_code=201
)
async def add_contract_insurance(
    contract_id: UUID, body: RequirementIn, who: Writer
) -> ContractInsuranceOut:
    """409 conflict when the contract already requires this kind; change it by removing it."""
    raise NotBuiltError


@requirements_router.delete(
    "/{contract_id}/insurance/{requirement_id}",
    operation_id="removeContractInsurance",
    status_code=204,
)
async def remove_contract_insurance(
    contract_id: UUID, requirement_id: UUID, who: Writer
) -> Response:
    raise NotBuiltError
