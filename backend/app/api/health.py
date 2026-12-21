from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, bool]:
    """Liveness only: no auth, no database round trip."""
    return {"ok": True}
