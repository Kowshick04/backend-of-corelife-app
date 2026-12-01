from fastapi import APIRouter
from app.api.v1.points import router as points_router
from app.api.v1.energy import router as energy_router
from app.api.v1.production import router as production_router
from app.api.v1.maintenance import router as maintenance_router
from app.api.v1.zyren import router as zyren_router
from app.api.v1.economics import router as economics_router
from app.api.v1.updates import router as updates_router
from app.api.v1.scada import router as scada_router

api_router = APIRouter()
api_router.include_router(points_router)
api_router.include_router(energy_router)
api_router.include_router(production_router)
api_router.include_router(maintenance_router)
api_router.include_router(zyren_router)
api_router.include_router(economics_router)
api_router.include_router(updates_router)
api_router.include_router(scada_router)
