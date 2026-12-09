import logging

from fastapi import FastAPI, Request, status
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.monitoring import report
from app.templating import templates


# services raise these; the handler below picks the status code,
# so the API and the pages report the same problem the same way
class AppError(Exception):
    status_code = status.HTTP_400_BAD_REQUEST
    detail = "Bad request"

    def __init__(self, detail: str | None = None):
        super().__init__(detail or self.detail)
        self.detail = detail or self.detail


class NotAuthenticated(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    detail = "Not authenticated"


class NotFound(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    detail = "Not found"


class Forbidden(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    detail = "Not enough permissions"


class Conflict(AppError):
    status_code = status.HTTP_409_CONFLICT
    detail = "Conflict"


class TooManyRequests(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    detail = "Too many attempts. Wait a few minutes and try again."


class ValidationFailed(AppError):
    # for rules pydantic can't check, e.g. "registration closed"
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    detail = "Invalid data"


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def handle_app_error(request: Request, exc: AppError):
        if request.url.path.startswith("/api"):
            headers = {"WWW-Authenticate": "Bearer"} if isinstance(exc, NotAuthenticated) else None
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=headers)
        if isinstance(exc, NotAuthenticated):
            # HX-Redirect makes htmx reload the whole page instead of swapping the login form in
            return RedirectResponse("/login", status.HTTP_303_SEE_OTHER, headers={"HX-Redirect": "/login"})
        return error_page(request, exc.status_code, exc.detail)

    # FastAPI's own errors (unknown URL, a letter where an id should be) are JSON by default;
    # on the pages they get the same error page as ours
    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api"):
            return await http_exception_handler(request, exc)
        detail = "Page not found" if exc.status_code == 404 else exc.detail
        return error_page(request, exc.status_code, detail)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api"):
            return await request_validation_exception_handler(request, exc)
        return error_page(request, status.HTTP_404_NOT_FOUND, "Page not found")

    @app.exception_handler(Exception)
    def handle_crash(request: Request, exc: Exception):
        # exc_info=exc: the handler runs after the except block, so .exception() alone has no traceback
        logging.getLogger("app").error("Unhandled error on %s", request.url.path, exc_info=exc)
        # the id ties what the person tells us to the report in Sentry
        error_id = report(exc)
        if request.url.path.startswith("/api"):
            return JSONResponse({"detail": "Internal server error", "error_id": error_id}, status_code=500)
        return error_page(request, 500, "Something went wrong. Please try again.", error_id)


def error_page(request: Request, status_code: int, detail: str, error_id: str | None = None):
    return templates.TemplateResponse(
        request, "error.html",
        {"status_code": status_code, "detail": detail, "error_id": error_id, "user": _cookie_user(request)},
        status_code=status_code,
    )


def _cookie_user(request: Request):
    # so the error page keeps the logged-in menu; imported here because app.deps imports this module
    from app.database import SessionLocal
    from app.deps import COOKIE_NAME
    from app.services.sessions import check_token

    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    with SessionLocal() as session:
        login = check_token(session, token)
        return login.user if login else None
