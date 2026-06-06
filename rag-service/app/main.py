from fastapi import FastAPI
from contextlib import asynccontextmanager
from app.routes import search, ingest, health
from app.embeddings.embedder import Embedder
from app.services.db import Database
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting RAG service — connecting to DB and loading embedder...")
    await Database.connect()
    await Embedder.init()
    logger.info("RAG service ready")
    yield
    await Database.disconnect()


app = FastAPI(
    title="ConfigAI RAG Service",
    description="Retrieval-Augmented Generation over incident history",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(health.router, tags=["health"])
app.include_router(search.router, prefix="/rag", tags=["search"])
app.include_router(ingest.router, prefix="/rag", tags=["ingest"])
