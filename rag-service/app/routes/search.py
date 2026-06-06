from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.embeddings.embedder import Embedder
from app.services.db import Database
from typing import Optional

router = APIRouter()


class SearchRequest(BaseModel):
    query: str
    top_k: int = 3
    service_filter: Optional[str] = None


class IncidentResult(BaseModel):
    incident_id: str
    title: str
    description: str
    service: str
    severity: str
    root_cause: str
    resolution: str
    similarity_score: float
    occurred_at: str


class SearchResponse(BaseModel):
    query: str
    results: list[IncidentResult]
    context_for_llm: str  # pre-formatted string ready to inject into LLM prompt


@router.post("/search", response_model=SearchResponse)
async def semantic_search(req: SearchRequest):
    """
    Core RAG endpoint. Embeds the query, runs cosine similarity search
    against incident_embeddings, and returns the top-k most similar
    past incidents — plus a pre-formatted context block for LLM injection.
    """
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    # 1. Embed the incoming query
    query_embedding = await Embedder.embed(req.query)

    # 2. pgvector cosine similarity search
    service_clause = "AND i.service = $3" if req.service_filter else ""
    params = [query_embedding, req.top_k]
    if req.service_filter:
        params.append(req.service_filter)

    rows = await Database.fetch(
        f"""
        SELECT
            i.id,
            i.title,
            i.description,
            i.service,
            i.severity,
            i.root_cause,
            i.resolution,
            i.occurred_at,
            1 - (ie.embedding <=> $1::vector) AS similarity
        FROM incident_embeddings ie
        JOIN incidents i ON ie.incident_id = i.id
        WHERE 1=1 {service_clause}
        ORDER BY ie.embedding <=> $1::vector
        LIMIT $2
        """,
        *params,
    )

    results = [
        IncidentResult(
            incident_id=str(row["id"]),
            title=row["title"],
            description=row["description"],
            service=row["service"],
            severity=row["severity"],
            root_cause=row["root_cause"],
            resolution=row["resolution"],
            similarity_score=round(float(row["similarity"]), 4),
            occurred_at=str(row["occurred_at"]),
        )
        for row in rows
    ]

    # 3. Format retrieved incidents as LLM context
    context_blocks = []
    for i, r in enumerate(results, 1):
        context_blocks.append(
            f"[Past Incident {i} — similarity {r.similarity_score:.2f}]\n"
            f"Service: {r.service} | Severity: {r.severity}\n"
            f"Title: {r.title}\n"
            f"Root cause: {r.root_cause}\n"
            f"Resolution: {r.resolution}\n"
        )

    context_for_llm = (
        "The following past incidents are semantically similar to the current issue:\n\n"
        + "\n---\n".join(context_blocks)
        if context_blocks
        else "No similar past incidents found."
    )

    return SearchResponse(
        query=req.query,
        results=results,
        context_for_llm=context_for_llm,
    )
