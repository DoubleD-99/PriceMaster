"""Магазины - GET /stores."""

from fastapi import APIRouter

from backend.app.api.deps import DbDep, UserDep
from backend.app.schemas import ErrorResponse, StoreOut
from backend.app.services import stores

router = APIRouter(tags=["Магазины"])


@router.get(
    "/stores",
    response_model=list[StoreOut],
    summary="Список доступных магазинов",
    responses={401: {"model": ErrorResponse}},
)
async def list_stores(db: DbDep, user: UserDep) -> list[StoreOut]:
    rows = await stores.list_stores(db, store_ids=user.store_ids)
    return [StoreOut.model_validate(row) for row in rows]
