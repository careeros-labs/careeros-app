"""Insurance for C2C work: the policies a person holds (certificates of insurance) and what each
contract requires."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.offers import insurance
from careeros_api.offers.insurance_schemas import (
    ContractInsuranceOut,
    InsurancePolicyIn,
    InsurancePolicyListOut,
    InsurancePolicyOut,
    InsurancePolicyPatch,
    InsuranceRequirementIn,
)
from careeros_api.platform.errors import ErrorOut

_RESPONSES: dict[int | str, dict[str, object]] = {
    code: {"model": ErrorOut} for code in (401, 403, 404, 409, 422)
}
policies_router = APIRouter(
    prefix="/api/v1/insurance/policies", tags=["offers"], responses=_RESPONSES
)
requirements_router = APIRouter(prefix="/api/v1/contracts", tags=["offers"], responses=_RESPONSES)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@policies_router.get("", operation_id="listPolicies")
async def list_policies(request: Request, who: Reader) -> InsurancePolicyListOut:
    return await insurance.list_policies(request.app.state.pool, request.app.state.kek, who)


@policies_router.post("", operation_id="createPolicy", status_code=201)
async def create_policy(
    body: InsurancePolicyIn, request: Request, who: Writer
) -> InsurancePolicyOut:
    """The policy number is stored sealed with your own key."""
    return await insurance.create_policy(request.app.state.pool, request.app.state.kek, who, body)


@policies_router.get("/{policy_id}", operation_id="getPolicy")
async def get_policy(policy_id: UUID, request: Request, who: Reader) -> InsurancePolicyOut:
    """The one answer with the whole policy number; lists show only the last 4."""
    return await insurance.get_policy(request.app.state.pool, request.app.state.kek, who, policy_id)


@policies_router.patch("/{policy_id}", operation_id="updatePolicy")
async def update_policy(
    policy_id: UUID, body: InsurancePolicyPatch, request: Request, who: Writer
) -> InsurancePolicyOut:
    return await insurance.update_policy(
        request.app.state.pool, request.app.state.kek, who, policy_id, body
    )


@policies_router.delete("/{policy_id}", operation_id="deletePolicy", status_code=204)
async def delete_policy(policy_id: UUID, request: Request, who: Writer) -> Response:
    await insurance.delete_policy(request.app.state.pool, who, policy_id)
    return Response(status_code=204)


@requirements_router.get("/{contract_id}/insurance", operation_id="getContractInsurance")
async def get_contract_insurance(
    contract_id: UUID, request: Request, who: Reader
) -> ContractInsuranceOut:
    """Each insurance the contract requires, with your best matching policy and a status:
    missing, too_low (your cover is below the minimum), expired, expiring (30 days) or ok."""
    return await insurance.get_contract_insurance(
        request.app.state.pool, request.app.state.kek, who, contract_id
    )


@requirements_router.post(
    "/{contract_id}/insurance", operation_id="addContractInsurance", status_code=201
)
async def add_contract_insurance(
    contract_id: UUID, body: InsuranceRequirementIn, request: Request, who: Writer
) -> ContractInsuranceOut:
    """409 conflict when the contract already requires this kind; change it by removing it."""
    return await insurance.add_requirement(
        request.app.state.pool, request.app.state.kek, who, contract_id, body
    )


@requirements_router.delete(
    "/{contract_id}/insurance/{requirement_id}",
    operation_id="removeContractInsurance",
    status_code=204,
)
async def remove_contract_insurance(
    contract_id: UUID, requirement_id: UUID, request: Request, who: Writer
) -> Response:
    await insurance.remove_requirement(request.app.state.pool, who, contract_id, requirement_id)
    return Response(status_code=204)
