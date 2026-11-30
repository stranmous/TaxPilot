import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from threading import Thread

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import (
    analytics,
    auth,
    compliance,
    copilot,
    documents,
    exports,
    health,
    profile,
    security,
    tax,
    transactions,
    wealth,
)
from app.copilot.retriever import warm_retriever_cache
from app.core.config import get_settings


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if "PYTEST_CURRENT_TEST" not in os.environ and os.environ.get("TAXPILOT_SKIP_RAG_WARMUP") != "1":
        Thread(target=warm_retriever_cache, name="taxpilot-rag-warmup", daemon=True).start()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "TaxPilot Pakistan Tax Intelligence & Compliance Platform API. "
            "All FBR tax calculations use deterministic Decimal statutory engines (zero LLM tax math)."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    prefix = settings.api_v1_prefix
    app.include_router(health.router, prefix=prefix)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(profile.router, prefix=prefix)
    app.include_router(tax.router, prefix=prefix)
    app.include_router(wealth.router, prefix=prefix)
    app.include_router(security.router, prefix=prefix)
    app.include_router(analytics.router, prefix=prefix)
    app.include_router(documents.router, prefix=prefix)
    app.include_router(transactions.router, prefix=prefix)
    app.include_router(copilot.router, prefix=prefix)
    app.include_router(compliance.router, prefix=prefix)
    app.include_router(exports.router, prefix=prefix)

    return app


app = create_app()
