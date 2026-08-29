class DomainError(Exception):
    code = "domain_error"
    status_code = 400
    message = "请求无效"


class ValidationError(DomainError):
    code = "invalid_request"
    message = "请求参数无效"


class InvalidCredentials(DomainError):
    code = "invalid_credentials"
    status_code = 401
    message = "凭据无效"


class InvalidToken(DomainError):
    code = "invalid_token"
    status_code = 401
    message = "令牌无效或已过期"


class EmailAlreadyRegistered(DomainError):
    code = "email_already_registered"
    status_code = 409
    message = "该邮箱已被注册"


class UsernameAlreadyTaken(DomainError):
    code = "username_already_taken"
    status_code = 409
    message = "该用户名已被占用"


class VerificationCodeInvalid(DomainError):
    code = "verification_code_invalid"
    message = "验证码无效或已过期"


class VerificationCodeLocked(DomainError):
    code = "verification_code_locked"
    status_code = 429
    message = "验证码错误次数过多，请重新获取"


class RateLimited(DomainError):
    code = "rate_limited"
    status_code = 429
    message = "操作过于频繁，请稍后再试"


class OAuthStateInvalid(DomainError):
    code = "oauth_state_invalid"
    message = "授权请求无效或已过期"


class OAuthProviderError(DomainError):
    code = "oauth_provider_unavailable"
    status_code = 502
    message = "第三方登录服务暂时不可用"


class UnverifiedOAuthEmail(DomainError):
    code = "oauth_email_unverified"
    message = "第三方邮箱未验证，无法用于账号登录或绑定"


class ExternalServiceError(DomainError):
    code = "external_service_unavailable"
    status_code = 502
    message = "依赖服务暂时不可用，请稍后重试"
