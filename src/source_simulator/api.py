"""Partner REST API: payment provider and ad platform behind one gateway.

It behaves like a third-party API: token authentication, keyset pagination and no way to see
records before the provider publishes them. ``/_simulator/faults`` exists only to reproduce outages.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

RESOURCES = {
    "payments": """
        SELECT payment_id, order_id, attempt, method, status, amount_cents, created_at, updated_at,
               payment_id AS _key
        FROM partner.payments
        WHERE visible_at <
            (SELECT last_day + 1 FROM partner.simulation)::timestamp AT TIME ZONE 'UTC'
    """,
    "campaigns": """
        SELECT campaign_code, campaign_name, channel, starts_on, ends_on, daily_budget_cents,
               updated_at, campaign_code AS _key
        FROM partner.campaigns
    """,
    "campaign-spend": """
        SELECT campaign_code, spend_date, impressions, clicks, spend_cents, updated_at,
               campaign_code || '|' || spend_date AS _key
        FROM partner.campaign_spend
    """,
}


class Fault(BaseModel):
    """Answer ``status`` to the next ``times`` requests after letting ``after`` succeed."""

    status: int = Field(503, ge=400, le=599)
    after: int = Field(0, ge=0)
    times: int = Field(1, ge=0)


def _encode(cursor: tuple[str, str]) -> str:
    return base64.urlsafe_b64encode(json.dumps(cursor).encode()).decode()


def _decode(token: str) -> tuple[str, str]:
    try:
        moment, key = json.loads(base64.urlsafe_b64decode(token))
        datetime.fromisoformat(moment)
    except (ValueError, TypeError) as error:
        raise HTTPException(400, "invalid page_token") from error
    return moment, key


@asynccontextmanager
async def _lifespan(app: FastAPI):
    app.state.fault = Fault(times=0)
    yield


app = FastAPI(title="Partner API (simulated)", lifespan=_lifespan)


def authenticate(authorization: Annotated[str, Header()] = "") -> None:
    expected = f"Bearer {os.environ['PARTNER_API_TOKEN']}"
    if not secrets.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(401, "invalid token")


@app.middleware("http")
async def inject_fault(request: Request, call_next):
    if request.url.path.startswith("/v1/"):
        fault: Fault = request.app.state.fault
        if fault.after > 0:
            fault.after -= 1
        elif fault.times > 0:
            fault.times -= 1
            return JSONResponse({"detail": "injected fault"}, status_code=fault.status)
    return await call_next(request)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.put("/_simulator/faults", dependencies=[Depends(authenticate)])
def configure_fault(fault: Fault, request: Request) -> Fault:
    request.app.state.fault = fault
    return fault


@app.get("/v1/{resource}", dependencies=[Depends(authenticate)])
def list_resource(
    resource: str,
    updated_since: datetime,
    updated_until: datetime,
    page_token: str | None = None,
    page_size: Annotated[int, Query(ge=1, le=1000)] = 500,
) -> dict:
    if resource not in RESOURCES:
        raise HTTPException(404, "unknown resource")
    base_query = RESOURCES[resource]
    after = _decode(page_token) if page_token else ("-infinity", "")
    query = f"""
        SELECT * FROM ({base_query}) AS resource
        WHERE updated_at >= %s AND updated_at < %s AND (updated_at, _key) > (%s::timestamptz, %s)
        ORDER BY updated_at, _key
        LIMIT %s
    """  # noqa: S608 - base_query comes from the constant above
    with psycopg.connect(os.environ["SIM_SHOP_DSN"], row_factory=dict_row) as conn:
        rows = conn.execute(query, (updated_since, updated_until, *after, page_size + 1)).fetchall()
    page, has_more = rows[:page_size], len(rows) > page_size
    token = _encode((page[-1]["updated_at"].isoformat(), page[-1]["_key"])) if has_more else None
    data = [{k: v for k, v in row.items() if k != "_key"} for row in page]
    return {"data": data, "next_page_token": token}
