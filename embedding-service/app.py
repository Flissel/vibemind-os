"""Fail-closed HTTP wrapper around the Shared OpenFang embedding factory."""
from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from typing import Any, List
from urllib.parse import urlsplit, urlunsplit
from urllib.request import urlopen

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from vibemind_shared import (
    get_embedding_config,
    get_embedding_model,
    get_provider_info,
)

# Rolle und erwartete Vektorbreite sind KEINE Dienst-Politik: die Rolle waehlt
# der Betreiber (eine Rolle je Vektorraum), die Breite steht in der Shared-Config
# unter `dim`. Frueher stand hier 3072 fest — dadurch konnte der Dienst nach der
# Embedder-Migration nicht mehr in die 1024er-Collections des Brain schreiben.
EMBEDDING_ROLE = os.environ.get("EMBEDDING_ROLE", "fungus_search")


def _zahl(name: str, vorgabe: int, mindestens: int, hoechstens: int) -> int:
    try:
        return min(hoechstens, max(mindestens, int(os.environ.get(name, str(vorgabe)))))
    except ValueError:
        return vorgabe


# Befund 30.11.2026: Ein Stapel mit Hunderten Texten belegte das Modell minutenlang
# (es rechnet nacheinander). Alle anderen Aufrufe warteten, auch die Probe unter
# /health, die selbst einbettet; Docker beendete den Dienst daraufhin - viermal an
# einem Tag, jedes Mal nach einem Start von brain-core. Deshalb:
#   STAPEL  ein grosser Stapel geht in Teilen an das Modell; dazwischen kommen die
#           anderen Aufrufe an die Reihe.
#   /live   Probe ohne Modellaufruf, fuer den Healthcheck des Containers. Ein
#           Neustart des Dienstes heilt ein beschaeftigtes Modell nicht.
#   WARM_S  haelt das Modell geladen, wenn laenger niemand einbettet. Bisher tat das
#           nebenbei die Probe unter /health (alle 15 s). 0 schaltet es ab.
STAPEL = _zahl("EMBEDDING_STAPEL", 16, 1, 256)
WARM_S = _zahl("EMBEDDING_WARM_S", 240, 0, 24 * 3600)

logger = logging.getLogger("embedding_service")

@asynccontextmanager
async def _lebenszeit(_app: FastAPI):
    if WARM_S > 0:
        threading.Thread(target=_warmhalter, daemon=True, name="warmhalter").start()
    yield


app = FastAPI(title="embedding-service", lifespan=_lebenszeit)

_uhr = time.monotonic
_zuletzt_eingebettet: float | None = None


class EmbedRequest(BaseModel):
    text: str


class EmbedResponse(BaseModel):
    vector: List[float]


class EmbedBatchRequest(BaseModel):
    texts: List[str]


class EmbedBatchResponse(BaseModel):
    vectors: List[List[float]]


def _embedding_config() -> dict[str, Any]:
    config = get_embedding_config(EMBEDDING_ROLE)
    if (
        not isinstance(config.get("driver"), str)
        or not config["driver"].strip()
        or not isinstance(config.get("provider"), str)
        or not config["provider"].strip()
        or not isinstance(config.get("model"), str)
        or not config["model"].strip()
        or int(config.get("dim", 0)) <= 0
    ):
        raise RuntimeError(
            f"{EMBEDDING_ROLE} must name a complete embedding backend "
            "(driver, provider, model, dim) in the shared config"
        )
    return config


def _embedding_backend() -> tuple[dict[str, Any], Any]:
    config = _embedding_config()
    return config, get_embedding_model(EMBEDDING_ROLE)


def _vectors(encoded: Any, dimension: int) -> List[List[float]]:
    value = encoded.tolist() if hasattr(encoded, "tolist") else encoded
    if not isinstance(value, list) or any(
        not isinstance(vector, list)
        or len(vector) != dimension
        or any(isinstance(component, bool) or not isinstance(component, (int, float)) for component in vector)
        for vector in value
    ):
        raise ValueError("Shared embedding factory returned an invalid vector response")
    return value


def _openfang_health_target(config: dict[str, Any]) -> tuple[str, float]:
    provider = get_provider_info(EMBEDDING_ROLE)
    if provider.get("provider") != config.get("provider") or provider.get("provider") != "openfang":
        raise RuntimeError("Shared fungus_search provider is not OpenFang")

    base_url = str(provider.get("base_url", ""))
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise RuntimeError("Shared OpenFang base URL is invalid")
    if parsed.path.rstrip("/") != "/v1":
        raise RuntimeError("Shared OpenFang base URL must resolve the v1 endpoint")

    timeout = float(provider.get("timeout_seconds", 0))
    if timeout <= 0:
        raise RuntimeError("Shared OpenFang timeout is invalid")
    return urlunsplit((parsed.scheme, parsed.netloc, "/api/health", "", "")), timeout


def _check_openfang_health(config: dict[str, Any]) -> None:
    health_url, timeout = _openfang_health_target(config)
    with urlopen(health_url, timeout=timeout) as response:
        if not 200 <= response.status < 300:
            raise RuntimeError(f"OpenFang health returned HTTP {response.status}")


@app.get("/health")
def health() -> dict[str, Any]:
    try:
        config, backend = _embedding_backend()
        if config["provider"] == "openfang":
            _check_openfang_health(config)
        else:
            # Gemessen 2026-09-03: die reine Erreichbarkeitssonde meldete
            # monatelang "ok", waehrend /embed mit 429 ausfiel. Fuer jeden
            # anderen Provider beweist der Health-Pfad das Embedding selbst.
            _vectors(backend.encode(["health"]), int(config["dim"]))
    except Exception as exc:
        logger.warning("embedding service health check failed: %s", exc)
        raise HTTPException(status_code=503, detail="embedding service unavailable") from exc
    return {"status": "ok", "model": config["model"], "dim": int(config["dim"])}


@app.get("/live")
def live() -> dict[str, str]:
    """Der Prozess antwortet. Fragt weder das Modell noch den Provider."""
    return {"status": "ok"}


def _embed(inputs: List[str]) -> List[List[float]]:
    global _zuletzt_eingebettet
    config, backend = _embedding_backend()
    dimension = int(config["dim"])
    vectors: List[List[float]] = []
    for start in range(0, len(inputs), STAPEL):
        part = inputs[start:start + STAPEL]
        part_vectors = _vectors(backend.encode(part), dimension)
        if len(part_vectors) != len(part):
            raise ValueError(f"expected {len(part)} embeddings, got {len(part_vectors)}")
        vectors.extend(part_vectors)
    _zuletzt_eingebettet = _uhr()
    return vectors


def warmhalten_einmal(jetzt: float | None = None) -> bool:
    """Bettet einen kurzen Text ein, wenn seit WARM_S niemand eingebettet hat.
    True, wenn eingebettet wurde. Wirft nie."""
    global _zuletzt_eingebettet
    if WARM_S <= 0:
        return False
    jetzt = _uhr() if jetzt is None else jetzt
    if _zuletzt_eingebettet is not None and jetzt - _zuletzt_eingebettet < WARM_S:
        return False
    try:
        _embed(["warm"])
    except Exception as exc:
        logger.warning("keeping the embedding model loaded failed: %s", exc)
        return False
    _zuletzt_eingebettet = jetzt
    return True


def _warmhalter() -> None:
    while True:
        time.sleep(min(30, max(5, WARM_S // 4 or 5)))
        warmhalten_einmal()


@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest) -> EmbedResponse:
    try:
        vectors = _embed([req.text])
        vector = vectors[0]
    except Exception as exc:
        logger.warning("/embed through Shared OpenFang factory failed: %s", exc)
        raise HTTPException(status_code=502, detail="embedding request failed") from exc
    return EmbedResponse(vector=vector)


@app.post("/embed/batch", response_model=EmbedBatchResponse)
def embed_batch(req: EmbedBatchRequest) -> EmbedBatchResponse:
    if not req.texts:
        return EmbedBatchResponse(vectors=[])
    try:
        vectors = _embed(req.texts)
        if len(vectors) != len(req.texts):
            raise ValueError(
                f"expected {len(req.texts)} embeddings, got {len(vectors)}"
            )
    except Exception as exc:
        logger.warning("/embed/batch through Shared OpenFang factory failed: %s", exc)
        raise HTTPException(status_code=502, detail="embedding request failed") from exc
    return EmbedBatchResponse(vectors=vectors)
