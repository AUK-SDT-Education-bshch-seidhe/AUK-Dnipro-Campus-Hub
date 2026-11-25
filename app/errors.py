from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse, RedirectResponse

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
        return templates.TemplateResponse(
            request,
            "error.html",
            {"status_code": exc.status_code, "detail": exc.detail},
            status_code=exc.status_code,
        )
