from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer

MODEL_NAME = "BAAI/bge-small-en-v1.5"

model_holder: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    model_holder["model"] = SentenceTransformer(MODEL_NAME)
    yield
    model_holder.clear()


app = FastAPI(title="embedding-sidecar", lifespan=lifespan)


class EmbedRequest(BaseModel):
    text: str


class EmbedResponse(BaseModel):
    embedding: list[float]
    dim: int
    model: str


@app.get("/health")
def health():
    return {"status": "ok", "model_loaded": "model" in model_holder}


@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest):
    model: SentenceTransformer = model_holder["model"]
    vector = model.encode(req.text, normalize_embeddings=True)
    return EmbedResponse(embedding=vector.tolist(), dim=len(vector), model=MODEL_NAME)
