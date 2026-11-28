import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.api.router import router
from app.api.v1.endpoints.health import router as health_router
from app.core.cookies import is_cross_site_mutation
from app.core.rate_limiter import limiter, rate_limit_exceeded_handler
from app.core.config import settings
from app.core.logging import setup_logging, request_id_context
from app.core.metrics import register_metrics
from app.core.sentry import init_sentry
from app.exceptions.handlers import register_exception_handlers

logger = logging.getLogger("app.main")

# Initialize Sentry before the app boots so startup errors are captured.
# init_sentry() is a no-op when SENTRY_DSN is unset (tests/dev).
init_sentry()

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
)

setup_logging()
register_exception_handlers(app)

# CORS — allow the Next.js frontend to call this API from a different origin.
if settings.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# Rate limiting (slowapi). A single shared limiter is wired here so rate-limit
# decorators on endpoints all report against the same state.
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

app.include_router(health_router)
app.include_router(router)


@app.middleware("http")
async def csrf_origin_middleware(request: Request, call_next):
    """Reject cross-site, cookie-authenticated state changes (CSRF guard).

    Complements SameSite=Lax cookies with explicit Origin validation — see
    :func:`app.core.cookies.is_cross_site_mutation`.
    """
    if is_cross_site_mutation(request):
        logger.warning(
            "Blocked cross-site mutation from origin %s (%s %s)",
            request.headers.get("origin"), request.method, request.url.path,
        )
        return JSONResponse(
            status_code=403,
            content={"detail": "Cross-site request rejected", "code": "csrf_rejected"},
        )
    return await call_next(request)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    request.state.request_id = request_id

    with request_id_context(request_id):
        response = await call_next(request)

    response.headers["X-Request-ID"] = request_id
    return response


# Register Prometheus metrics last so the middleware becomes the outermost
# layer, counting every incoming request (including rate-limited 429s). The
# ``GET /metrics`` endpoint is exempt from slowapi and is not self-counted.
register_metrics(app)


@app.get("/")
def root():
    logger.info("Root endpoint hit")
    return {
        "message": "AetherLab Backend Running",
    }
