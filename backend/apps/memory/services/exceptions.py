from rest_framework import status
from rest_framework.exceptions import APIException


class MemoryConflict(APIException):
    status_code = 409
    default_detail = 'Memory vectorization is already in progress.'
    default_code = 'memory_vectorization_in_progress'


class MemoryTaskDispatchFailed(APIException):
    status_code = 503
    default_detail = 'Failed to dispatch the vectorization task. Please try again later.'
    default_code = 'memory_vectorization_dispatch_failed'


class _EnglishPayloadException(APIException):
    default_code = 'memory_error'

    def __init__(self, detail=None, code=None):
        message = detail or self.default_detail
        super().__init__(
            detail={'detail': message, 'error': message},
            code=code,
        )


class MemoryEditLockConflict(_EnglishPayloadException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = 'This memory is currently locked for editing. Please try again later.'
    default_code = 'memory_edit_lock_conflict'


class MemoryEditLockUnavailable(_EnglishPayloadException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = 'Memory edit lock service is temporarily unavailable. Please retry.'
    default_code = 'memory_edit_lock_unavailable'


class MemoryServiceError(Exception):
    def __init__(self, message, code='memory_invalid_parameter'):
        super().__init__(message)
        self.message = message
        self.code = code
