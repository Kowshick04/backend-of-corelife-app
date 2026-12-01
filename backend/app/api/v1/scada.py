import asyncio
import datetime
import json
from typing import Optional
from fastapi import APIRouter, Depends, Security
from fastapi.security import HTTPAuthorizationCredentials
from sse_starlette.sse import EventSourceResponse
from app.core.config import settings
from app.core.security import security_bearer, get_current_user
from app.services.db_service import db_service

router = APIRouter(prefix="/scada", tags=["Live SCADA Database Stream"])


async def optional_scada_auth(
    auth: Optional[HTTPAuthorizationCredentials] = Security(security_bearer),
):
    """Enforces Keycloak Bearer token only when SCADA_REQUIRE_AUTH=True."""
    if settings.SCADA_REQUIRE_AUTH:
        return await get_current_user(auth)
    return {"username": "public_scada_viewer"}


@router.get("/latest", summary="Get latest wide-table snapshot for all 4 SCADA topics")
async def get_latest_scada_snapshot(_user: dict = Depends(optional_scada_auth)):
    snapshots = db_service.get_latest_snapshots()
    return {
        "status": "success",
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        **snapshots,
    }


@router.get("/stream", summary="Single unified live SSE stream of PostgreSQL SCADA data")
async def stream_live_scada(_user: dict = Depends(optional_scada_auth)):
    """
    Streams live SCADA data over a single HTTP SSE URL:
    1. Immediately emits `scada_snapshot` from PostgreSQL on connect.
    2. Emits `scada_update` immediately whenever a new MQTT packet is saved to PostgreSQL.
    3. Sends a 15-second keepalive heartbeat when idle.
    """
    loop = asyncio.get_running_loop()
    queue = db_service.subscribe(loop)

    async def event_generator():
        try:
            initial = {
                "updated_topic": "snapshot",
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                **db_service.get_latest_snapshots(),
            }
            yield {
                "event": "scada_snapshot",
                "data": json.dumps(initial),
            }

            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield {
                        "event": "scada_update",
                        "data": json.dumps(payload),
                    }
                except asyncio.TimeoutError:
                    yield {"comment": "keepalive"}
        except (asyncio.CancelledError, GeneratorExit):
            pass
        finally:
            db_service.unsubscribe(loop, queue)

    return EventSourceResponse(
        event_generator(),
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
