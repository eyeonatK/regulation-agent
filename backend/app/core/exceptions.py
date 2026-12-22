from __future__ import annotations


class AgentError(Exception):
    status_code = 400
    code = "agent_error"

    def __init__(self, message: str, *, detail: str | None = None):
        super().__init__(message)
        self.message = message
        self.detail = detail


class NotFound(AgentError):
    status_code = 404
    code = "not_found"


class PermissionDenied(AgentError):
    status_code = 403
    code = "permission_denied"


class ValidationFailed(AgentError):
    status_code = 422
    code = "validation_failed"


class GuardTripped(AgentError):
    status_code = 400
    code = "guard_tripped"


class RateLimited(AgentError):
    status_code = 429
    code = "rate_limited"


class ExternalServiceError(AgentError):
    status_code = 502
    code = "external_service_error"


class ModeNotAvailable(AgentError):
    status_code = 409
    code = "mode_not_available"


class ApprovalRequired(AgentError):
    status_code = 409
    code = "approval_required"


class AuthFailed(AgentError):
    status_code = 401
    code = "auth_failed"

    def __init__(self, message: str = "사번 또는 비밀번호가 올바르지 않습니다.",
                 *, detail: str | None = None):
        super().__init__(message, detail=detail)
