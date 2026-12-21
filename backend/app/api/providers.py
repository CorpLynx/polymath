from fastapi import APIRouter, Request

from app.providers.registry import ProviderRegistry
from app.schemas.providers import ProviderInfo
from app.security import CurrentToken

router = APIRouter(prefix="/v1")


@router.get("/providers", response_model=list[ProviderInfo], response_model_by_alias=True)
async def list_providers(request: Request, _: CurrentToken) -> list[ProviderInfo]:
    """Configured providers, their model per role and capabilities. Also the app's connection test."""
    registry: ProviderRegistry = request.app.state.providers
    return registry.describe()
