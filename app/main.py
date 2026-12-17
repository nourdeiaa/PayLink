import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.bootstrap import bootstrap
from app.core.errors import DomainError

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap()
    yield


app = FastAPI(
    title="PayLink API",
    description="Digital wallet and bill-payment backend (modular monolith).",
    version="2.0.0",
    lifespan=lifespan,
)
app.include_router(router)


@app.exception_handler(DomainError)
async def domain_error_handler(_: Request, exc: DomainError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.code, "message": exc.message})


@app.get("/", tags=["Operations"])
def home():
    return {"message": "PayLink application is running", "docs": "/docs"}


@app.get("/health", tags=["Operations"])
def health():
    return {"status": "healthy"}
