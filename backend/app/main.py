import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import clock, services
from .routers import audit, auth, inventory, operations

# Interactive API docs are disabled by default (they expose the API surface publicly).
# Set TOOLROOM_ENABLE_DOCS=true to enable /docs for development.
ENABLE_DOCS = os.getenv("TOOLROOM_ENABLE_DOCS", "").strip().lower() in ("1", "true", "yes")

# No wildcard CORS. The production build is same-origin and the Vite dev server proxies
# /api, so CORS is not needed at all by default. For a split deployment set
# TOOLROOM_CORS_ORIGINS=http://host1:5173,http://host2:5173 (explicit origins only).
CORS_ORIGINS = [o.strip() for o in os.getenv("TOOLROOM_CORS_ORIGINS", "").split(",") if o.strip()]

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"
    ),
}
MAX_API_BODY_BYTES = 1_000_000  # 1 MB is far above any legitimate request for this app


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Create tables, seed sample data (if empty) and ensure default login accounts exist.
    services.init_database()
    yield


app = FastAPI(
    title="Tool Room Gauge & Cutting-Tool Manager",
    version="1.2.0",
    lifespan=lifespan,
    docs_url="/docs" if ENABLE_DOCS else None,
    redoc_url=None,
    openapi_url="/openapi.json" if ENABLE_DOCS else None,
)

if CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Protection"],
        max_age=600,
    )


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api"):
        # Reject oversized request bodies early.
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_API_BODY_BYTES:
            return JSONResponse(status_code=413, content={"detail": "Request body too large."})
    response = await call_next(request)
    # Interactive docs (only when explicitly enabled) load assets from a CDN, so skip CSP there.
    is_docs = path.startswith(("/docs", "/redoc", "/openapi.json"))
    for name, value in SECURITY_HEADERS.items():
        if is_docs and name == "Content-Security-Policy":
            continue
        response.headers.setdefault(name, value)
    if path.startswith("/api"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    """Return a readable single-string detail for validation errors."""
    messages = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", []) if p not in ("body", "query", "path"))
        msg = err.get("msg", "Invalid value")
        messages.append(f"{loc}: {msg}" if loc else msg)
    return JSONResponse(status_code=422, content={"detail": "Invalid input — " + "; ".join(messages)})


# ---- Public endpoints (no login required) -----------------------------------
@app.get("/api")
def api_root():
    return {"name": "Tool Room Gauge & Cutting-Tool Manager API"}


@app.get("/api/health")
def health():
    return {"status": "ok", "business_date": clock.today_ist().isoformat()}


# ---- Routers -----------------------------------------------------------------
app.include_router(auth.router)       # login/register are public; /me and /logout check the session
app.include_router(inventory.router)  # signed-in users; master-data changes need Supervisor
app.include_router(operations.router) # signed-in users; undo / cancel reservation need Supervisor
app.include_router(audit.router)      # signed-in users

# ---- Serve the built React app when available (single-port LAN deployment) ---
FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if (FRONTEND_DIST / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
