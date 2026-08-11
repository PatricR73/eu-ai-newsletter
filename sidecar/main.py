"""Embedding + LLM sidecar: single place for embed, judge, and relevance scoring."""
from __future__ import annotations

import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

# Local pytest runs from sidecar/; Docker copies judge/scorer modules into /app.
_SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if _SCRIPTS.is_dir() and str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import anthropic
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from sentence_transformers import SentenceTransformer

from llm_judge import MalformedJudgeResponse, judge_pair
from relevance_scorer import MalformedScorerResponse, score_article
from summarizer import MalformedSummaryResponse, summarize_article

MODEL_NAME = "BAAI/bge-small-en-v1.5"
CONFIG_DIR = Path(os.environ.get("CONFIG_DIR", "/app/config"))

model_holder: dict = {}


def _load_json(name: str) -> dict:
    path = CONFIG_DIR / name
    if not path.is_file():
        # Local/dev fallback when running pytest from sidecar/
        fallback = Path(__file__).resolve().parent.parent / "config" / name
        path = fallback if fallback.is_file() else path
    try:
        with path.open() as f:
            return json.load(f)
    except FileNotFoundError as e:
        raise HTTPException(status_code=500, detail=f"missing config: {path}") from e


def _anthropic_client() -> anthropic.Anthropic:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="ANTHROPIC_API_KEY is not set")
    return anthropic.Anthropic(api_key=api_key)


@asynccontextmanager
async def lifespan(app: FastAPI):
    model_holder["model"] = SentenceTransformer(MODEL_NAME)
    yield
    model_holder.clear()


app = FastAPI(title="eu-ai-newsletter-sidecar", lifespan=lifespan)


class EmbedRequest(BaseModel):
    text: str


class EmbedResponse(BaseModel):
    embedding: list[float]
    dim: int
    model: str


class Article(BaseModel):
    outlet: str
    source_type: str
    date: str
    headline: str
    body: str


class JudgeRequest(BaseModel):
    article_a: Article
    article_b: Article
    score: float = Field(..., description="Cosine similarity between the pair")


class JudgeResponse(BaseModel):
    decision: Literal["MATCH", "DISTINCT"]
    reasoning: str


class RelevanceRequest(BaseModel):
    outlet: str
    source_type: str
    date: str
    headline: str
    body: str


class RelevanceResponse(BaseModel):
    score: int
    justification: str
    qualifying_threshold: int
    qualifies: bool


class SummarizeRequest(BaseModel):
    outlet: str
    source_type: str
    date: str
    headline: str
    body: str


class SummarizeResponse(BaseModel):
    summary: str
    analysis: str


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model_loaded": "model" in model_holder,
        "anthropic_configured": bool(os.environ.get("ANTHROPIC_API_KEY")),
    }


@app.get("/thresholds/dedup")
def dedup_thresholds():
    data = _load_json("dedup_thresholds.json")
    return {
        "auto_distinct_below": data["auto_distinct_below"],
        "auto_match_above": data["auto_match_above"],
        "ambiguous_band": data["ambiguous_band"],
    }


@app.get("/thresholds/relevance")
def relevance_thresholds():
    data = _load_json("relevance_threshold.json")
    return {"qualifying_threshold": data["qualifying_threshold"]}


@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest):
    model: SentenceTransformer = model_holder["model"]
    vector = model.encode(req.text, normalize_embeddings=True)
    return EmbedResponse(embedding=vector.tolist(), dim=len(vector), model=MODEL_NAME)


@app.post("/judge", response_model=JudgeResponse)
def judge(req: JudgeRequest):
    client = _anthropic_client()
    try:
        result = judge_pair(
            client,
            req.article_a.model_dump(),
            req.article_b.model_dump(),
            req.score,
        )
    except MalformedJudgeResponse as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    except anthropic.APIError as e:
        raise HTTPException(status_code=502, detail=f"anthropic error: {e}") from e
    return JudgeResponse(**result)


@app.post("/relevance", response_model=RelevanceResponse)
def relevance(req: RelevanceRequest):
    client = _anthropic_client()
    threshold = int(_load_json("relevance_threshold.json")["qualifying_threshold"])
    try:
        result = score_article(client, req.model_dump())
    except MalformedScorerResponse as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    except anthropic.APIError as e:
        raise HTTPException(status_code=502, detail=f"anthropic error: {e}") from e
    score = int(result["score"])
    return RelevanceResponse(
        score=score,
        justification=result["justification"],
        qualifying_threshold=threshold,
        qualifies=score >= threshold,
    )


@app.post("/summarize", response_model=SummarizeResponse)
def summarize(req: SummarizeRequest):
    client = _anthropic_client()
    try:
        result = summarize_article(client, req.model_dump())
    except MalformedSummaryResponse as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    except anthropic.APIError as e:
        raise HTTPException(status_code=502, detail=f"anthropic error: {e}") from e
    return SummarizeResponse(**result)
