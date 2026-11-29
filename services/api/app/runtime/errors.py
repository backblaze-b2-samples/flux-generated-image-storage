"""Map service-layer errors to HTTP statuses, in one place."""

from collections.abc import Callable

from fastapi import HTTPException

from app.service.errors import (
    ConflictError,
    EraseIncompleteError,
    InvalidRequestError,
    NotFoundError,
    ServiceError,
)

_STATUS: dict[type[ServiceError], int] = {
    NotFoundError: 404,
    InvalidRequestError: 400,
    ConflictError: 409,
    EraseIncompleteError: 500,
}

# Documented on every lifecycle route so the contract lists the error shapes.
ERROR_RESPONSES: dict[int | str, dict] = {
    400: {"description": "Value not allowed by the registry or key layout"},
    404: {"description": "User or image not found"},
    409: {"description": "A job targets the user, or the user is being erased"},
    502: {"description": "Storage request failed"},
}


def call[T](fn: Callable[[], T]) -> T:
    try:
        return fn()
    except ServiceError as e:
        raise HTTPException(status_code=_STATUS.get(type(e), 400), detail=e.detail) from None
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=f"Storage request failed: {e}") from None
