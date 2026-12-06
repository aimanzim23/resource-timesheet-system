"""One place that turns every failure into the same JSON error body.

    {"error": {"code": "...", "message": "...", "details": {...}}}

Status mapping (decision D19, agreed in Phase 6):

| Failure                                         | HTTP |
|-------------------------------------------------|------|
| Not logged in / bad token                       | 401  |
| Wrong role, or service raises PermissionDenied  | 403  |
| Object outside the caller's scope (scoped lookup)| 404  |
| Bad shape (serializer) or a broken business rule | 400  |
| Business rule about CURRENT STATE (see below)   | 409  |
| Throttled                                       | 429  |

409 is used for the three codes where the request was fine but the resource is
in the wrong state: already_assigned, duplicate_entry, invalid_transition.
Every other BusinessRuleError (not_assigned, future_date, project_inactive,
comment_required, ...) is a 400: the request itself is not acceptable.
422 was considered and rejected: 400/409 are more common and easier to explain.

Unexpected errors are NOT handled here (we return None): Django answers 500
without leaking details, and logging records the traceback.
"""

from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from config.exceptions import BusinessRuleError

CONFLICT_CODES = {"already_assigned", "duplicate_entry", "invalid_transition"}


def error_body(code, message, details=None):
    return {"error": {"code": code, "message": message, "details": details or {}}}


def api_exception_handler(exc, context):
    if isinstance(exc, BusinessRuleError):
        http_status = (
            status.HTTP_409_CONFLICT if exc.code in CONFLICT_CODES else status.HTTP_400_BAD_REQUEST
        )
        return Response(error_body(exc.code, exc.message), status=http_status)

    # A model-level ValidationError (from full_clean in a service) means the
    # payload was not acceptable: report it as a 400, never as a 500.
    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "error_dict") else exc.messages
        exc = exceptions.ValidationError(detail=detail)

    # DRF already maps Http404 and Django's PermissionDenied to 404/403 and sets
    # headers such as WWW-Authenticate (401) and Retry-After (429).
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        response.data = error_body("validation_error", "The request data is invalid.", response.data)
    else:
        response.data = error_body(_code(exc), str(response.data["detail"]))
    return response


def _code(exc):
    if isinstance(exc, exceptions.APIException):
        return str(exc.get_codes())
    if isinstance(exc, PermissionDenied):
        return "permission_denied"
    if isinstance(exc, Http404):
        return "not_found"
    return "error"
