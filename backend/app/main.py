from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import clock, services
from .routers import audit, auth, inventory, operations


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Create tables, seed sample data (if empty) and ensure default login accounts exist.
    services.init_database()
    yield


app = FastAPI(
    title="Tool Room Gauge & Cutting-Tool Manager",
    version="1.1.0",
    lifespan=lifespan,
)

# LAN-only app: the frontend may be served from another host/port (Vite dev server).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
    return {"name": "Tool Room Gauge & Cutting-Tool Manager API", "docs": "/docs"}


@app.get("/api/health")
def health():
    return {"status": "ok", "business_date": clock.today_ist().isoformat()}


# ---- Routers -----------------------------------------------------------------
app.include_router(auth.router)       # /api/auth/login is public; /me and /logout check the token
app.include_router(inventory.router)  # signed-in users; master-data changes need Supervisor
app.include_router(operations.router) # signed-in users; undo / cancel reservation need Supervisor
app.include_router(audit.router)      # signed-in users

# ---- Serve the built React app when available (single-port LAN deployment) ---
FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if (FRONTEND_DIST / "index.html").is_file():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
