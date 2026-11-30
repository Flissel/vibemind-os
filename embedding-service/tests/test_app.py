from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient


class _Backend:
    def __init__(self, vectors: list[list[float]]) -> None:
        self.vectors = vectors
        self.calls: list[list[str]] = []

    def encode(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        return self.vectors


class _HealthResponse:
    def __init__(self, status: int) -> None:
        self.status = status

    def __enter__(self) -> _HealthResponse:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        return None


@pytest.fixture
def service_module(monkeypatch: pytest.MonkeyPatch):
    backend = _Backend([[0.1, 0.2, 0.3]])
    shared = types.ModuleType("vibemind_shared")
    shared.get_embedding_config = lambda role: {
        "driver": "openai",
        "provider": "openfang",
        "model": "text-embedding-3-large",
        "dim": 3072,
    }
    shared.get_embedding_model = lambda role: backend
    shared.get_provider_info = lambda role: {
        "provider": "openfang",
        "base_url": "http://openfang.test/v1",
        "timeout_seconds": 8.0,
    }
    monkeypatch.setitem(sys.modules, "vibemind_shared", shared)
    sys.modules.pop("app", None)
    module = importlib.import_module("app")
    return module, backend


def test_service_source_has_no_service_owned_provider_or_transport_policy(service_module) -> None:
    module, _ = service_module
    source = Path(module.__file__).read_text(encoding="utf-8")

    for forbidden in (
        "OPENFANG_URL",
        "OPENFANG_API_KEY",
        "httpx",
        "EMBEDDING_MODEL",
        "MAX_RETRIES",
        "RETRY_BACKOFF",
    ):
        assert forbidden not in source


def test_container_uses_one_pinned_shared_source_with_the_existing_service_context() -> None:
    service_dir = Path(__file__).resolve().parents[1]
    dockerfile = (service_dir / "Dockerfile").read_text(encoding="utf-8")
    requirements = (service_dir / "requirements.txt").read_text(encoding="utf-8")

    assert "COPY shared/" not in dockerfile
    assert "COPY requirements.txt ." in dockerfile
    assert "COPY app.py ." in dockerfile
    assert "apt-get install -y --no-install-recommends git" in dockerfile
    shared_requirements = [
        line
        for line in requirements.splitlines()
        if line.startswith("vibemind-shared @")
    ]
    assert shared_requirements == [
        "vibemind-shared @ git+https://github.com/Flissel/vibemind-shared.git"
        "@609dda92e0f4370c03085a7e2ff6a6f492693d0d"
    ]


def test_embed_batch_uses_only_the_fungus_search_shared_factory_role(
    service_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, backend = service_module
    roles: list[str] = []
    monkeypatch.setattr(
        module,
        "get_embedding_config",
        lambda role: roles.append(role) or {
            "driver": "openai",
            "provider": "openfang",
            "model": "text-embedding-3-large",
            "dim": 3072,
        },
    )
    monkeypatch.setattr(module, "get_embedding_model", lambda role: roles.append(role) or backend)
    backend.vectors = [[0.1] * 3072, [0.2] * 3072]

    response = TestClient(module.app).post(
        "/embed/batch", json={"texts": ["first", "second"]}
    )

    assert response.status_code == 200
    assert [len(vector) for vector in response.json()["vectors"]] == [3072, 3072]
    assert roles == ["fungus_search", "fungus_search"]
    assert backend.calls == [["first", "second"]]


def test_embed_preserves_fungus_search_model_and_3072_dimension(service_module) -> None:
    module, backend = service_module
    backend.vectors = [[0.1] * 3072]

    response = TestClient(module.app).post("/embed", json={"text": "one"})

    assert response.status_code == 200
    assert len(response.json()["vector"]) == 3072


def test_embed_fails_closed_when_fungus_search_config_dimension_is_not_3072(
    service_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = service_module
    monkeypatch.setattr(
        module,
        "get_embedding_config",
        lambda role: {
            "driver": "openai",
            "provider": "openfang",
            "model": "text-embedding-3-large",
            "dim": 1536,
        },
    )

    response = TestClient(module.app).post("/embed", json={"text": "wrong config dim"})

    assert response.status_code == 502
    assert response.json()["detail"] == "embedding request failed"


@pytest.mark.parametrize(
    "vectors",
    [
        [[0.1] * 1536],
        [["not-a-number"] * 3072],
    ],
)
def test_embed_fails_closed_on_invalid_shared_vector_shape_or_values(service_module, vectors) -> None:
    module, backend = service_module
    backend.vectors = vectors

    response = TestClient(module.app, raise_server_exceptions=False).post(
        "/embed", json={"text": "invalid vector"}
    )

    assert response.status_code == 502
    assert response.json()["detail"] == "embedding request failed"


def test_embed_batch_fails_closed_when_shared_vector_count_mismatches_input(service_module) -> None:
    module, backend = service_module
    backend.vectors = [[0.1] * 3072]

    response = TestClient(module.app).post(
        "/embed/batch", json={"texts": ["first", "second"]}
    )

    assert response.status_code == 502
    assert response.json()["detail"] == "embedding request failed"


def test_embed_fails_closed_when_shared_embedding_config_is_missing(
    service_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, backend = service_module
    monkeypatch.setattr(
        module,
        "get_embedding_config",
        lambda role: (_ for _ in ()).throw(FileNotFoundError("missing llm_config.yml")),
    )

    response = TestClient(module.app).post("/embed", json={"text": "missing config"})

    assert response.status_code == 502
    assert response.json()["detail"] == "embedding request failed"
    assert backend.calls == []


def test_embed_does_not_add_a_retry_outside_shared_factory_authority(
    service_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = service_module
    calls: list[str] = []

    def unavailable_factory(role: str):
        calls.append(role)
        raise RuntimeError("OpenFang unavailable after shared retry budget")

    monkeypatch.setattr(module, "get_embedding_model", unavailable_factory)

    response = TestClient(module.app).post("/embed", json={"text": "fail closed"})

    assert response.status_code == 502
    assert calls == ["fungus_search"]


def test_health_fails_closed_when_shared_factory_configuration_is_missing(
    service_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = service_module
    monkeypatch.setattr(
        module,
        "get_embedding_config",
        lambda role: (_ for _ in ()).throw(FileNotFoundError("missing llm_config.yml")),
    )

    response = TestClient(module.app).get("/health")

    assert response.status_code == 503
    assert response.json()["detail"] == "embedding service unavailable"


def test_health_fails_closed_when_configured_openfang_is_unreachable(
    service_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = service_module
    calls: list[tuple[str, float]] = []

    def unreachable(url: str, *, timeout: float):
        calls.append((url, timeout))
        raise URLError("connection refused")

    monkeypatch.setattr(module, "urlopen", unreachable)

    response = TestClient(module.app).get("/health")

    assert response.status_code == 503
    assert response.json()["detail"] == "embedding service unavailable"
    assert calls == [("http://openfang.test/api/health", 8.0)]


def test_health_uses_fungus_search_provider_info_and_fails_closed_on_mismatch(
    service_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = service_module
    roles: list[str] = []
    monkeypatch.setattr(
        module,
        "get_provider_info",
        lambda role: roles.append(role) or {
            "provider": "openai",
            "base_url": "http://openfang.test/v1",
            "timeout_seconds": 8.0,
        },
    )

    response = TestClient(module.app).get("/health")

    assert response.status_code == 503
    assert response.json()["detail"] == "embedding service unavailable"
    assert roles == ["fungus_search"]


def test_health_returns_200_only_when_configured_openfang_is_reachable(
    service_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = service_module
    roles: list[str] = []
    monkeypatch.setattr(
        module,
        "get_provider_info",
        lambda role: roles.append(role) or {
            "provider": "openfang",
            "base_url": "http://openfang.test/v1",
            "timeout_seconds": 8.0,
        },
    )
    monkeypatch.setattr(module, "urlopen", lambda url, *, timeout: _HealthResponse(200))

    response = TestClient(module.app).get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "model": "text-embedding-3-large",
        "dim": 3072,
    }
    assert roles == ["fungus_search"]


def test_health_fails_closed_on_non_success_openfang_health_response(
    service_module, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = service_module
    monkeypatch.setattr(module, "urlopen", lambda url, *, timeout: _HealthResponse(503))

    response = TestClient(module.app).get("/health")

    assert response.status_code == 503
    assert response.json()["detail"] == "embedding service unavailable"

def _service_with_role(monkeypatch, role, config, vectors):
    """Baut den Dienst fuer eine beliebige Rolle — die Rolle wird beim Import
    aus der Umgebung gelesen, also VOR dem Import setzen."""
    backend = _Backend(vectors)
    shared = types.ModuleType("vibemind_shared")
    shared.get_embedding_config = lambda r: dict(config)
    shared.get_embedding_model = lambda r: backend
    shared.get_provider_info = lambda r: {
        "provider": config["provider"],
        "base_url": "http://ollama.test/v1",
        "timeout_seconds": 8.0,
    }
    monkeypatch.setitem(sys.modules, "vibemind_shared", shared)
    monkeypatch.setenv("EMBEDDING_ROLE", role)
    sys.modules.pop("app", None)
    return importlib.import_module("app"), backend


_BRAIN_KG = {
    "driver": "ollama",
    "provider": "ollama",
    "model": "qwen3-embedding:0.6b",
    "dim": 1024,
}


def test_embed_serves_a_second_role_at_its_own_dimension(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Der Brain-KG braucht 1024-dim Vektoren aus einem lokalen Modell; die
    Breite kommt aus der Rolle, nicht aus einer Konstante im Dienst."""
    module, backend = _service_with_role(
        monkeypatch, "brain_kg", _BRAIN_KG, [[0.1] * 1024]
    )
    response = TestClient(module.app).post("/embed", json={"text": "hallo"})

    assert response.status_code == 200
    assert len(response.json()["vector"]) == 1024
    assert module.EMBEDDING_ROLE == "brain_kg"


def test_embed_fails_closed_when_the_vector_width_misses_the_role_dimension(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ein Modell, das eine andere Breite liefert als die Rolle vorgibt, wuerde
    unbrauchbare Vektoren in eine bestehende Collection schreiben."""
    module, _ = _service_with_role(
        monkeypatch, "brain_kg", _BRAIN_KG, [[0.1] * 2560]
    )
    response = TestClient(module.app).post("/embed", json={"text": "hallo"})

    assert response.status_code == 502


def test_health_of_a_non_openfang_role_proves_the_embedding_itself(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gemessen 2026-09-03: die reine Erreichbarkeitssonde meldete "ok",
    waehrend /embed mit 429 ausfiel. Fuer andere Provider muss /health das
    Embedding wirklich ausfuehren."""
    module, backend = _service_with_role(
        monkeypatch, "brain_kg", _BRAIN_KG, [[0.1] * 1024]
    )
    response = TestClient(module.app).get("/health")

    assert response.status_code == 200
    assert backend.calls == [["health"]]

    module, _ = _service_with_role(
        monkeypatch, "brain_kg", _BRAIN_KG, [[0.1] * 7]
    )
    assert TestClient(module.app).get("/health").status_code == 503


# ── 30.11.2026: der Dienst wurde nach jedem Start von brain-core beendet ──────
#
# Ein Stapel mit Hunderten Texten belegte das Modell minutenlang (es rechnet
# nacheinander). Die Gesundheitsprobe bettet selbst ein, kam nicht mehr durch,
# und Docker beendete den Dienst - mitten in der Arbeit, die er gerade tat.

class _Zaehlend:
    """Liefert je Text einen Vektor und merkt sich die Stapelgroessen."""

    def __init__(self, dim: int, fehler_bei: int = 0) -> None:
        self.dim = dim
        self.calls: list[list[str]] = []
        self._fehler_bei = fehler_bei

    def encode(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self._fehler_bei and len(self.calls) == self._fehler_bei:
            raise RuntimeError("Modell antwortet nicht")
        return [[0.1] * self.dim for _ in texts]


def _dienst_mit(monkeypatch, backend, **umgebung):
    shared = types.ModuleType("vibemind_shared")
    shared.get_embedding_config = lambda r: dict(_BRAIN_KG)
    shared.get_embedding_model = lambda r: backend
    shared.get_provider_info = lambda r: {
        "provider": "ollama",
        "base_url": "http://ollama.test/v1",
        "timeout_seconds": 8.0,
    }
    monkeypatch.setitem(sys.modules, "vibemind_shared", shared)
    monkeypatch.setenv("EMBEDDING_ROLE", "brain_kg")
    for name, wert in umgebung.items():
        monkeypatch.setenv(name, wert)
    sys.modules.pop("app", None)
    return importlib.import_module("app")


def test_live_antwortet_ohne_das_modell_zu_fragen(monkeypatch: pytest.MonkeyPatch) -> None:
    """Die Probe, an der Docker den Dienst misst, darf nicht in der Warteschlange
    des Modells stehen. /health beweist weiter das Einbetten selbst."""
    backend = _Zaehlend(1024)
    module = _dienst_mit(monkeypatch, backend)

    response = TestClient(module.app).get("/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert backend.calls == []


def test_live_antwortet_auch_wenn_das_einbetten_scheitert(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _dienst_mit(monkeypatch, _Zaehlend(1024, fehler_bei=1))
    client = TestClient(module.app)

    assert client.get("/health").status_code == 503
    assert client.get("/live").status_code == 200


def test_ein_grosser_stapel_geht_in_teilen_an_das_modell(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = _Zaehlend(1024)
    module = _dienst_mit(monkeypatch, backend)

    response = TestClient(module.app).post(
        "/embed/batch", json={"texts": [f"erfundener Text {i}" for i in range(40)]}
    )

    assert response.status_code == 200
    assert len(response.json()["vectors"]) == 40
    assert [len(call) for call in backend.calls] == [16, 16, 8]


def test_die_stapelgroesse_kommt_aus_der_umgebung(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = _Zaehlend(1024)
    module = _dienst_mit(monkeypatch, backend, EMBEDDING_STAPEL="4")

    response = TestClient(module.app).post(
        "/embed/batch", json={"texts": [f"erfundener Text {i}" for i in range(10)]}
    )

    assert response.status_code == 200
    assert [len(call) for call in backend.calls] == [4, 4, 2]


def test_eine_unlesbare_stapelgroesse_faellt_auf_die_vorgabe(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _dienst_mit(monkeypatch, _Zaehlend(1024), EMBEDDING_STAPEL="viele")
    assert module.STAPEL == 16


def test_scheitert_ein_teil_scheitert_der_stapel_ohne_weitere_teile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = _Zaehlend(1024, fehler_bei=2)
    module = _dienst_mit(monkeypatch, backend)

    response = TestClient(module.app).post(
        "/embed/batch", json={"texts": [f"erfundener Text {i}" for i in range(48)]}
    )

    assert response.status_code == 502
    assert len(backend.calls) == 2


def test_warmhalten_fragt_nur_nach_einer_ruhezeit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne die einbettende Probe haelt nichts mehr das Modell geladen; nach
    fuenf Minuten Ruhe wuerde der naechste Satz das Nachladen bezahlen."""
    backend = _Zaehlend(1024)
    module = _dienst_mit(monkeypatch, backend, EMBEDDING_WARM_S="240")

    assert module.warmhalten_einmal(jetzt=1000.0) is True          # noch nie eingebettet
    assert backend.calls == [["warm"]]
    assert module.warmhalten_einmal(jetzt=1100.0) is False         # erst 100 s her
    assert module.warmhalten_einmal(jetzt=1241.0) is True
    assert len(backend.calls) == 2


def test_echte_aufrufe_zaehlen_als_warm(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = _Zaehlend(1024)
    module = _dienst_mit(monkeypatch, backend, EMBEDDING_WARM_S="240")
    monkeypatch.setattr(module, "_uhr", lambda: 5000.0)

    assert TestClient(module.app).post("/embed", json={"text": "erfunden"}).status_code == 200
    assert module.warmhalten_einmal(jetzt=5100.0) is False
    assert len(backend.calls) == 1


def test_warmhalten_laesst_sich_abschalten_und_wirft_nie(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = _Zaehlend(1024)
    module = _dienst_mit(monkeypatch, backend, EMBEDDING_WARM_S="0")
    assert module.warmhalten_einmal(jetzt=1000.0) is False
    assert backend.calls == []

    module = _dienst_mit(monkeypatch, _Zaehlend(1024, fehler_bei=1), EMBEDDING_WARM_S="240")
    assert module.warmhalten_einmal(jetzt=1000.0) is False


def test_die_rollen_config_schickt_einen_gescheiterten_aufruf_nicht_dreimal() -> None:
    """Die Wiederholung gehoert in die Config, nicht in den Dienst. Ohne die Angabe
    schickt der Client eine Anfrage, die in die Zeitgrenze lief, noch zweimal -
    der eine grosse Stapel belegte das Modell so drei statt einer Minute."""
    config = (Path(__file__).resolve().parents[1] / "llm_config.embedding-service.yml").read_text(
        encoding="utf-8"
    )
    ollama = config.split("  ollama:", 1)[1].split("  openfang:", 1)[0]
    assert "max_retries: 0" in ollama
    assert "timeout_seconds: 30" in ollama

