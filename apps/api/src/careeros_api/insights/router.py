from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.insights import compare as comparison
from careeros_api.insights import metrics, ranking, service, signals, whatif
from careeros_api.insights.dictionary import DICTIONARY
from careeros_api.insights.schemas import (
    CompareOut,
    InsightsOut,
    MetricDefOut,
    MetricDictionaryOut,
    MetricsOut,
    Period,
    PredictorsOut,
    RankingQualityOut,
    SignalOutcomesOut,
    WhatIfOut,
)
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/insights",
    tags=["insights"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)


@router.get("", operation_id="getInsights")
async def get_insights(
    request: Request, who: Annotated[Principal, Depends(signed_in)], days: Period = Period.month
) -> InsightsOut:
    """Your own numbers for the last 7, 30 or 90 days. Rates count applications sent in the
    period (by the day they were sent); `saved` counts jobs saved in it. A rate is a percent only
    from 30 applications, with a 95% range from 5; below that only "x of n". A rate is final only
    when every case is 30 days old (60 for offers), so with 7 or 30 days most rates are still open
    and replied-by-day is often "0 of 0"; 90 days gives settled numbers. A stage counts once it was
    reached, even if a mis-click was undone later."""
    return await service.insights(request.app.state.pool, who, int(days))


@router.get("/what-if", operation_id="getWhatIf")
async def get_what_if(request: Request, who: Annotated[Principal, Depends(signed_in)]) -> WhatIfOut:
    """How many more strong matches (excellent or good fit) the last 7 days of jobs would give if
    one saved preference were looser: workplace, job type, tax term, level or 10% lower pay. Read
    only: it scores a copy and saves nothing."""
    return await whatif.what_if(request.app.state.pool, request.app.state.kek, who)


@router.get("/ranking", operation_id="getRankingQuality")
async def get_ranking_quality(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> RankingQualityOut:
    """How good the job lists are for you (CO-EVAL-03): of the jobs shown to you in a top 25 in
    the last 30 days, the share you saved or applied to, weighted because lower places are seen
    less. Read only; "not enough data yet" below 100 shown jobs."""
    return await ranking.ranking(request.app.state.pool, who)


@router.get("/signals", operation_id="getSignalOutcomes")
async def get_signal_outcomes(
    request: Request,
    who: Annotated[Principal, Depends(signed_in)],
    days: Period = Period.quarter,
) -> SignalOutcomesOut:
    """For each signal a job showed (fit, sponsorship in the posting, who posted it): the replies,
    interviews and offers that followed the applications you sent. Read only."""
    return await signals.signal_outcomes(
        request.app.state.pool, request.app.state.kek, who, int(days)
    )


@router.get("/metrics/dictionary", operation_id="getMetricDictionary")
async def get_metric_dictionary(_: Annotated[Principal, Depends(signed_in)]) -> MetricDictionaryOut:
    """What every tracker number means: its plain definition, what is counted over what, the
    window and the small-number rule. The same words the code counts by."""
    return MetricDictionaryOut(metrics=[MetricDefOut(**m.model_dump()) for m in DICTIONARY])


@router.get("/metrics", operation_id="getMetrics")
async def get_metrics(
    request: Request, who: Annotated[Principal, Depends(signed_in)], days: Period = Period.month
) -> MetricsOut:
    """Positive response rate, screen rate, interviews per week and results by resume, for the
    applications you sent in the last 7, 30 or 90 days. Each number is defined in the metric
    dictionary and follows its small-number rule."""
    return await metrics.metrics(request.app.state.pool, who, int(days))


@router.get("/compare", operation_id="compareInsights")
async def compare_insights(
    request: Request,
    who: Annotated[Principal, Depends(signed_in)],
    by: Literal["source", "resume"],
    a: Annotated[str, Query(min_length=1, max_length=200)],
    b: Annotated[str, Query(min_length=1, max_length=200)],
    days: Period = Period.quarter,
) -> CompareOut:
    """Source A against source B (a board name such as greenhouse), or resume A against resume B (a
    file name, or "not recorded"), on the reply rate. Only when each side has 20 applications; a
    winner only at P(A better) of 0.9 or more."""
    return await comparison.compare(request.app.state.pool, who, by, a, b, int(days))


@router.get("/predictors", operation_id="getPredictors")
async def get_predictors(
    request: Request, who: Annotated[Principal, Depends(signed_in)], days: Period = Period.quarter
) -> PredictorsOut:
    """What predicts hiring, for your own search: interviews and applications per week, your
    channel mix, role breadth and days since your last interview. They describe your search and
    prove no cause."""
    return await metrics.predictors(request.app.state.pool, who, int(days))
