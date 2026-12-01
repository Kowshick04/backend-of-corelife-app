import asyncio
import json
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sse_starlette.sse import EventSourceResponse
from app.services.telemetry_cache import cache
from app.core.security import get_current_user

router = APIRouter(prefix="/points", tags=["Individual Telemetry Points"])

@router.get("", summary="Get all plant telemetry points with filtering")
async def get_all_points(
    domain: Optional[str] = Query(None, description="Filter by domain: ENERGY, PRODUCTION, MAINTENANCE"),
    area: Optional[str] = Query(None, description="Filter by plant area substring (e.g. Silos, PRDS)"),
    current_user: dict = Depends(get_current_user)
):
    """
    Returns full telemetry records for all 55 equipment assets in the plant.
    Supports filtering by operational domain (ISO 50001 Energy, ISA-95 Production, TPM Maintenance).
    """
    points = cache.get_all_points(domain=domain, area=area)
    return {
        "total_returned": len(points),
        "requested_by": current_user["username"],
        "user_role": current_user["roles"],
        "points": points
    }

@router.get("/{tag_id}", summary="Get individual telemetry point by Tag ID")
async def get_individual_point(
    tag_id: str,
    current_user: dict = Depends(get_current_user)
):
    """
    Granular Point Endpoint:
    Returns the real-time engineering values, electrical load, signals, quality,
    and de-morphed metadata for any individual tag (e.g. 'PT_PRDS_HDR_01', 'MTR_PMM_GBM').
    Also accepts morphed aliases (e.g. 'AUR_PRS_P_ZN01_01') or security tokens.
    """
    point = cache.get_point(tag_id)
    if not point:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Telemetry point '{tag_id}' not found in Lokmangal plant registry."
        )
    return point

@router.get("/stream/live", summary="Real-time Server-Sent Events (SSE) 2-Second Telemetry Stream")
async def stream_live_points(
    current_user: dict = Depends(get_current_user)
):
    """
    Pushes live delta telemetry events every 2 seconds directly to the frontend.
    Removes the need for aggressive HTTP polling.
    """
    async def event_generator():
        try:
            while True:
                pulse = cache.get_executive_pulse()
                yield {
                    "event": "telemetry_update",
                    "data": json.dumps(pulse)
                }
                await asyncio.sleep(2.0)
        except (asyncio.CancelledError, GeneratorExit):
            # Gracefully handle client disconnection without leaking coroutines
            pass

    return EventSourceResponse(event_generator())
