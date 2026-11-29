"""Service-layer errors; runtime/errors.py maps each to one HTTP status."""


class ServiceError(Exception):
    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(detail)


class NotFoundError(ServiceError):
    """404: the user or image is not in any manifest."""


class InvalidRequestError(ServiceError):
    """400: a value the registry or key layout does not allow."""


class ConflictError(ServiceError):
    """409: the user has a queued or running job, or an erase in progress."""


class EraseIncompleteError(ServiceError):
    """500: versions remained after an erase; the audit record says which."""

    def __init__(self, detail: str, audit_key: str):
        self.audit_key = audit_key
        super().__init__(detail)
