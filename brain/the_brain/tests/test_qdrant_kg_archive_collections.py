"""Fix-Runde 1, Finding 3: Archiv-Collections nicht im Default-Recall.

`COLLECTIONS["episodic_archive"]`/`["semantic_archive"]` (Task 6) sind
Altbestaende, die verschoben, nicht geloescht werden. `QdrantKG.search()`
ohne explizite `collection=`/`node_type=` sowie `mcmp_gardener._locate()`
duerfen sie nicht mit durchsuchen; ueber ein explizites
`collection="episodic_archive"` bleiben sie weiterhin erreichbar.
"""
from __future__ import annotations

import threading
from unittest.mock import MagicMock

from core import qdrant_kg as kgmod
from core.mcmp_gardener import MCMPGardener


def _make_kg():
    kg = kgmod.QdrantKG.__new__(kgmod.QdrantKG)  # __init__ umgehen, kein echtes Qdrant
    kg._qm = __import__("qdrant_client.http.models", fromlist=["models"])
    kg.client = MagicMock()
    kg.client.query_points.return_value = MagicMock(points=[])
    kg._embedder = MagicMock()  # _embedder_ready() gibt ihn direkt zurueck, kein HTTP
    kg._embed_lock = threading.Lock()
    return kg


def test_archive_collections_sind_logische_namen_aus_collections():
    assert kgmod.ARCHIVE_COLLECTIONS == {"episodic_archive", "semantic_archive"}
    for logisch in kgmod.ARCHIVE_COLLECTIONS:
        assert logisch in kgmod.COLLECTIONS


def test_search_default_ueberspringt_archiv_collections():
    kg = _make_kg()
    kg.search("irgendwas")
    aufgerufen = {c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list}
    archiv_namen = {kgmod.COLLECTIONS[c] for c in kgmod.ARCHIVE_COLLECTIONS}
    assert not (aufgerufen & archiv_namen)
    erwartet = {v for k, v in kgmod.COLLECTIONS.items() if k not in kgmod.NICHT_IM_RECALL}
    assert aufgerufen == erwartet


def test_search_explizite_archiv_collection_funktioniert_weiterhin():
    kg = _make_kg()
    kg.search("irgendwas", collection="episodic_archive")
    aufgerufen = {c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list}
    assert aufgerufen == {kgmod.COLLECTIONS["episodic_archive"]}


def test_search_andere_logische_collection_bleibt_unveraendert():
    kg = _make_kg()
    kg.search("irgendwas", collection="semantic")
    aufgerufen = {c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list}
    assert aufgerufen == {kgmod.COLLECTIONS["semantic"]}


def test_gardener_locate_ueberspringt_archiv_collections():
    kg = MagicMock()
    kg.client.retrieve.return_value = []  # ueberall "nicht gefunden"
    g = MCMPGardener(kg)
    g._locate("irgendeine-referenz")
    aufgerufen = {c.kwargs["collection_name"] for c in kg.client.retrieve.call_args_list}
    archiv_namen = {kgmod.COLLECTIONS[c] for c in kgmod.ARCHIVE_COLLECTIONS}
    assert not (aufgerufen & archiv_namen)
    # alle nicht-archivierten (und nicht abgeschirmten) Collections wurden weiterhin durchsucht
    erwartet = {v for k, v in kgmod.COLLECTIONS.items() if k not in kgmod.NICHT_IM_RECALL}
    assert erwartet <= aufgerufen


# ── Schlusspruefung M1: keine Kanten in/aus dem Archiv ──

def test_build_edges_ueberspringt_archiv_collections():
    kg = _make_kg()
    kg._build_edges("pid-1", "text", kgmod.NT_KNOWLEDGE_DOC, vector=[0.1, 0.2])
    aufgerufen = {c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list}
    archiv_namen = {kgmod.COLLECTIONS[c] for c in kgmod.ARCHIVE_COLLECTIONS}
    assert aufgerufen, "nicht-archivierte Collections werden weiter durchsucht"
    assert not (aufgerufen & archiv_namen)


# ── Schlusspruefung I2: Aktivierung ueberlebt das Neu-Indexieren ──

def _rec(payload):
    r = MagicMock()
    r.payload = payload
    return r


def test_upsert_behaelt_activation_strength_und_edge_weights():
    kg = _make_kg()
    kg._embedder.encode.return_value = [0.1, 0.2]
    kg.client.retrieve.return_value = [_rec({
        "linked": {"ideas": ["x"]}, "activation_strength": 3.0, "edge_weights": {"x": 0.5}})]
    kg._upsert_point(external_id="doc::bubble::a", node_type=kgmod.NT_KNOWLEDGE_DOC,
                     text="t", payload_extra={"titel": "A"})
    payload = kg.client.upsert.call_args.kwargs["points"][0].payload
    assert payload["activation_strength"] == 3.0
    assert payload["edge_weights"] == {"x": 0.5}
    assert payload["linked"] == {"ideas": ["x"]}


def test_upsert_explizite_activation_strength_gewinnt():
    kg = _make_kg()
    kg._embedder.encode.return_value = [0.1, 0.2]
    kg.client.retrieve.return_value = [_rec({"activation_strength": 3.0})]
    kg._upsert_point(external_id="doc::bubble::a", node_type=kgmod.NT_KNOWLEDGE_DOC,
                     text="t", payload_extra={"activation_strength": 0.0})
    payload = kg.client.upsert.call_args.kwargs["points"][0].payload
    assert payload["activation_strength"] == 0.0


def test_upsert_neuer_punkt_ohne_aktivierung():
    kg = _make_kg()
    kg._embedder.encode.return_value = [0.1, 0.2]
    kg.client.retrieve.return_value = []
    kg._upsert_point(external_id="doc::bubble::a", node_type=kgmod.NT_KNOWLEDGE_DOC,
                     text="t", payload_extra={})
    payload = kg.client.upsert.call_args.kwargs["points"][0].payload
    assert "activation_strength" not in payload and "edge_weights" not in payload


# ── Schlusspruefung I2: Gardener-Seeds streuen (zufaelliger Offset) ──

def test_gardener_seeds_scrollen_ab_zufaelligem_offset():
    kg = MagicMock()
    rec = MagicMock()
    rec.id = "p1"
    rec.payload = {}
    kg.client.scroll.return_value = ([rec], None)
    g = MCMPGardener(kg)
    g._sample_seeds(1)
    g._sample_seeds(1)
    offsets = [c.kwargs.get("offset") for c in kg.client.scroll.call_args_list]
    assert len(offsets) == 2
    assert all(o for o in offsets), "jeder Scroll braucht einen Offset"
    assert offsets[0] != offsets[1]


def test_gardener_seeds_leer_ab_offset_dann_von_vorne():
    kg = MagicMock()
    rec = MagicMock()
    rec.id = "p1"
    rec.payload = {}
    kg.client.scroll.side_effect = lambda **kw: ([], None) if kw.get("offset") else ([rec], None)
    g = MCMPGardener(kg)
    seeds = g._sample_seeds(1)
    assert [s[1] for s in seeds] == ["p1"]
    offsets = [c.kwargs.get("offset") for c in kg.client.scroll.call_args_list]
    assert offsets[0] and offsets[1] is None


# ── Karten der Suche nach Bedeutung: eigene, abgeschirmte Sammlung ──

KARTEN = "ideen-karten"


def test_karten_haben_eigenen_node_type_und_eigene_sammlung():
    assert kgmod.NT_IDEEN_KARTE == "ideen_karte" and kgmod.NT_IDEEN_KARTE in kgmod.ALL_NODE_TYPES
    assert kgmod.NODE_TYPE_TO_COLLECTION[kgmod.NT_IDEEN_KARTE] == "ideen_karten"
    assert kgmod.COLLECTIONS["ideen_karten"] == KARTEN
    assert kgmod.QdrantKG.collection_for(kgmod.NT_IDEEN_KARTE) == KARTEN
    assert kgmod.QdrantKG.collection_for(kgmod.NT_IDEA) == kgmod.COLLECTIONS["artifacts"]   # unveraendert
    assert kgmod.ABGESCHIRMTE_COLLECTIONS == {"ideen_karten"}
    assert kgmod.NICHT_IM_RECALL == kgmod.ARCHIVE_COLLECTIONS | {"ideen_karten"}


def test_karten_nicht_in_standardsuche_gardener_und_diskurs():
    from core import discourse_engine, mcmp_gardener

    assert "ideen_karten" not in kgmod.BRAIN_COLLECTIONS
    assert KARTEN not in mcmp_gardener.GARDEN_COLLECTIONS
    assert KARTEN not in mcmp_gardener.MUTABLE_COLLECTIONS
    assert KARTEN not in mcmp_gardener.ACTIVATION_ONLY_COLLECTIONS
    logisch = {quelle[0] for quelle in discourse_engine.SLICE_SOURCES}
    arten = {quelle[1] for quelle in discourse_engine.SLICE_SOURCES}
    assert "ideen_karten" not in logisch and kgmod.NT_IDEEN_KARTE not in arten


def test_search_default_ueberspringt_die_karten():
    kg = _make_kg()
    kg.search("Stadtfest")
    aufgerufen = {c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list}
    assert KARTEN not in aufgerufen and kgmod.COLLECTIONS["artifacts"] in aufgerufen


def test_build_edges_fasst_die_karten_nicht_an():
    kg = _make_kg()
    treffer = MagicMock()
    treffer.id, treffer.payload = "p-karte", {"node_type": kgmod.NT_IDEEN_KARTE, "linked": {}}
    kg.client.query_points.return_value = MagicMock(points=[treffer])
    kg._build_edges("pid-1", "Bühnenplan", kgmod.NT_THOUGHT, vector=[0.1, 0.2])
    gefragt = {c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list}
    beschrieben = {c.kwargs["collection_name"] for c in kg.client.set_payload.call_args_list}
    assert gefragt and KARTEN not in gefragt and KARTEN not in beschrieben


def test_build_edges_von_einer_karte_aus_tut_nichts():
    kg = _make_kg()
    kg._build_edges("pid-1", "Bühnenplan", kgmod.NT_IDEEN_KARTE, vector=[0.1, 0.2])
    assert not kg.client.query_points.called and not kg.client.set_payload.called


def test_gardener_locate_ueberspringt_die_karten():
    kg = MagicMock()
    kg.client.retrieve.return_value = []
    MCMPGardener(kg)._locate("karte::a0000001")
    aufgerufen = {c.kwargs["collection_name"] for c in kg.client.retrieve.call_args_list}
    assert aufgerufen and KARTEN not in aufgerufen


def test_upsert_einer_karte_landet_in_der_eigenen_sammlung_ohne_kanten():
    kg = _make_kg()
    kg.stats = {"errors": 0, "last_error": None}
    kg._embedder.encode.return_value = [0.1, 0.2]
    kg.client.retrieve.return_value = []
    pid = kg._upsert_point(external_id="karte::a0000001", node_type=kgmod.NT_IDEEN_KARTE,
                           text="Bühnenplan\nZwei Bühnen", payload_extra={"source": "ideen", "karte_id": "a0000001"})
    assert pid == kgmod._point_id("karte::a0000001")
    assert kg.client.upsert.call_args.kwargs["collection_name"] == KARTEN
    payload = kg.client.upsert.call_args.kwargs["points"][0].payload
    assert payload["node_type"] == kgmod.NT_IDEEN_KARTE and payload["source"] == "ideen"
    assert not kg.client.query_points.called and not kg.client.set_payload.called   # keine Kanten


def test_ensure_collections_legt_die_karten_bei_frischer_installation_an():
    from types import SimpleNamespace

    kg = _make_kg()
    kg.client.get_collections.return_value = SimpleNamespace(collections=[])
    kg.client.get_aliases.return_value = SimpleNamespace(aliases=[])
    kg._ensure_payload_indexes = MagicMock()
    kg.ensure_collections()
    physisch = f"{KARTEN}{kgmod.PHYSICAL_VERSION_SUFFIX}"
    angelegt = [c.kwargs["collection_name"] for c in kg.client.create_collection.call_args_list]
    assert physisch in angelegt
    aliase = [op.create_alias for c in kg.client.update_collection_aliases.call_args_list
              for op in c.kwargs["change_aliases_operations"]]
    assert any(a.alias_name == KARTEN and a.collection_name == physisch for a in aliase)
    assert any(c.args == (KARTEN,) for c in kg._ensure_payload_indexes.call_args_list)


# ── Abschirmung auch bei ausdruecklicher Nennung ──

PHYSISCH = f"{KARTEN}{kgmod.PHYSICAL_VERSION_SUFFIX}"


def test_ist_abgeschirmt_kennt_logisch_alias_physisch_und_node_type():
    for name in ("ideen_karten", KARTEN, PHYSISCH, kgmod.NT_IDEEN_KARTE, " Ideen-Karten ", "IDEEN_KARTE"):
        assert kgmod.ist_abgeschirmt(name), name
    for name in ("episodic", "episodic_archive", kgmod.COLLECTIONS["artifacts"], kgmod.NT_IDEA,
                 kgmod.NT_THOUGHT, "", None, 3):
        assert not kgmod.ist_abgeschirmt(name), name


def test_search_ausdruecklich_auf_die_karten_liefert_nichts(caplog):
    for kwargs in ({"collection": "ideen_karten"}, {"collection": KARTEN}, {"collection": PHYSISCH},
                   {"node_type": kgmod.NT_IDEEN_KARTE},
                   {"collection": "semantic", "node_type": kgmod.NT_IDEEN_KARTE}):
        kg = _make_kg()
        kg.client.query_points.return_value = MagicMock(points=[MagicMock(id="p", score=0.9, payload={
            "content": "Bühnenplan", "node_type": kgmod.NT_IDEEN_KARTE})])
        with caplog.at_level("WARNING"):
            assert kg.search("Stadtfest geheim", **kwargs) == [], kwargs
        assert not kg.client.query_points.called and not kg._embedder.encode.called, kwargs
    assert "abgeschirmte Sammlung" in caplog.text and "Stadtfest geheim" not in caplog.text


def test_search_andere_ausdrueckliche_wege_bleiben_offen():
    kg = _make_kg()
    kg.search("Stadtfest", node_type=kgmod.NT_IDEA)
    kg.search("Stadtfest", collection="episodic_archive")
    aufgerufen = [c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list]
    assert aufgerufen == [kgmod.COLLECTIONS["artifacts"], kgmod.COLLECTIONS["episodic_archive"]]


def _anfrage(kg):
    from types import SimpleNamespace
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(qdrant_kg=kg)))


def test_route_kg_search_gibt_fuer_die_karten_nichts_heraus():
    import asyncio
    import json

    from web.routers import introspection

    for kwargs in ({"collection": "ideen_karten"}, {"collection": PHYSISCH}, {"node_type": kgmod.NT_IDEEN_KARTE}):
        kg = _make_kg()
        kg.client.query_points.return_value = MagicMock(points=[MagicMock(id="p", score=0.9, payload={
            "content": "Bühnenplan", "node_type": kgmod.NT_IDEEN_KARTE})])
        antwort = asyncio.run(introspection.kg_search(_anfrage(kg), q="Stadtfest", **kwargs))
        daten = json.loads(antwort.body)
        assert antwort.status_code == 200 and daten["count"] == 0 and daten["hits"] == [], kwargs
        assert "Bühnenplan" not in antwort.body.decode("utf-8")


def test_route_kg_related_findet_keinen_karten_punkt():
    import asyncio
    import json

    from web.routers import introspection

    kg = MagicMock()
    karte = MagicMock(payload={"content": "Bühnenplan", "node_type": kgmod.NT_IDEEN_KARTE, "linked": {}})
    kg.client.retrieve.side_effect = lambda **kw: [karte] if kw["collection_name"] == KARTEN else []
    kennung = kgmod._point_id("karte::b0b1e001")
    antwort = asyncio.run(introspection.kg_related(_anfrage(kg), point_id=kennung))
    daten = json.loads(antwort.body)
    assert daten["found"] is False and "Bühnenplan" not in antwort.body.decode("utf-8")
    gefragt = {c.kwargs["collection_name"] for c in kg.client.retrieve.call_args_list}
    assert gefragt and KARTEN not in gefragt
    assert kgmod.COLLECTIONS["episodic_archive"] in gefragt          # Archiv bleibt wie bisher


def test_route_kg_stats_zeigt_die_anzahl_der_karten():
    import asyncio
    import json

    from web.routers import introspection

    kg = MagicMock()
    kg.stats = {}
    kg.client.get_collection.return_value = MagicMock(points_count=7)
    antwort = asyncio.run(introspection.kg_stats(_anfrage(kg)))
    daten = json.loads(antwort.body)
    assert daten["collections"]["ideen_karten"]["points_count"] == 7


# ── Positivliste: collection= nimmt nur erlaubte logische Namen ──

import pytest  # noqa: E402

ABGELEHNTE_SAMMLUNGEN = [
    pytest.param(kgmod.COLLECTIONS["semantic"], id="roher-qdrant-name-einer-erlaubten-sammlung"),
    pytest.param(kgmod.COLLECTIONS["episodic_archive"], id="roher-qdrant-name-des-archivs"),
    pytest.param(KARTEN, id="alias-der-karten"),
    pytest.param(PHYSISCH, id="physischer-name-der-karten"),
    pytest.param("ideen_karten", id="abgeschirmter-logischer-name"),
    pytest.param("IDEEN_KARTEN", id="abgeschirmt-gross"),
    pytest.param("Semantic", id="andere-schreibweise"),
    pytest.param("semantic ", id="leerraum"),
    pytest.param("semantic\n", id="zeilenende"),
    pytest.param("../semantic", id="sonderzeichen-pfad"),
    pytest.param("sem antic", id="sonderzeichen-leer"),
    pytest.param("semantic*", id="sonderzeichen-stern"),
    pytest.param("", id="leerer-text"),
    pytest.param("all", id="unbekannter-name"),
    pytest.param(["semantic"], id="liste"),
    pytest.param(3, id="zahl"),
    pytest.param({"semantic": 1}, id="dict"),
    pytest.param(b"semantic", id="bytes"),
]


@pytest.mark.parametrize("wert", ABGELEHNTE_SAMMLUNGEN)
def test_erlaubte_sammlung_lehnt_ab(wert):
    assert kgmod.erlaubte_sammlung(wert) is None


@pytest.mark.parametrize("wert", ABGELEHNTE_SAMMLUNGEN)
def test_search_mit_nicht_erlaubter_collection_fragt_nichts(wert, caplog):
    kg = _make_kg()
    with caplog.at_level("WARNING"):
        assert kg.search("Stadtfest geheim", collection=wert) == []
    assert not kg.client.query_points.called and not kg._embedder.encode.called
    assert "Stadtfest geheim" not in caplog.text and "leere Antwort" in caplog.text
    if isinstance(wert, str) and len(wert.strip()) >= 3:
        assert wert.strip() not in caplog.text          # nur Typ und Laenge, nie der Wert


@pytest.mark.parametrize("wert", [
    pytest.param(kgmod.NT_IDEEN_KARTE, id="node-type-der-karten"),
    pytest.param("IDEEN_KARTE", id="node-type-der-karten-gross"),
    pytest.param(KARTEN, id="alias-als-node-type"),
    pytest.param(5, id="zahl"),
    pytest.param(["thought"], id="liste"),
    pytest.param(b"thought", id="bytes"),
])
def test_search_mit_nicht_erlaubtem_node_type_fragt_nichts(wert):
    kg = _make_kg()
    assert kg.search("Stadtfest", node_type=wert) == []
    assert not kg.client.query_points.called and not kg._embedder.encode.called


def test_unbekannter_node_type_sucht_wie_bisher_in_episodic():
    for nt in ("plan_execution", "noch_unbekannt"):
        kg = _make_kg()
        kg.search("Stadtfest", node_type=nt)
        aufgerufen = [c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list]
        assert aufgerufen == [kgmod.COLLECTIONS["episodic"]], nt


# ── Zweite Sicherung: die aufgeloeste Liste wird vor der Abfrage geprueft ──

@pytest.mark.parametrize("aufgeloest", [KARTEN, PHYSISCH, "IDEEN-KARTEN",
                                        kgmod.COLLECTIONS["episodic_archive"], "", None])
def test_zweite_sicherung_ueber_node_type(aufgeloest, monkeypatch):
    kg = _make_kg()
    monkeypatch.setattr(kg, "collection_for", lambda node_type: aufgeloest)
    assert kg.search("Stadtfest", node_type=kgmod.NT_THOUGHT) == []
    assert not kg.client.query_points.called and not kg._embedder.encode.called


def test_zweite_sicherung_ueber_collection(monkeypatch):
    # Die erste Pruefung wird per Attrappe ausgehebelt: sie laesst durch und loest auf die Karten auf.
    for aufgeloest in (KARTEN, PHYSISCH):
        kg = _make_kg()
        monkeypatch.setattr(kgmod, "erlaubte_sammlung", lambda name, _a=aufgeloest: _a)
        assert kg.search("Stadtfest", collection="semantic") == []
        assert not kg.client.query_points.called and not kg._embedder.encode.called


def test_zweite_sicherung_kennt_nur_genaue_namen():
    ohne_archiv = kgmod.erlaubte_qdrant_namen(mit_archiv=False)
    mit_archiv = kgmod.erlaubte_qdrant_namen(mit_archiv=True)
    assert KARTEN not in mit_archiv and PHYSISCH not in mit_archiv
    assert kgmod.COLLECTIONS["episodic_archive"] in mit_archiv
    assert kgmod.COLLECTIONS["episodic_archive"] not in ohne_archiv
    assert mit_archiv - ohne_archiv == {kgmod.COLLECTIONS[c] for c in kgmod.ARCHIVE_COLLECTIONS}
    assert ohne_archiv == {v for k, v in kgmod.COLLECTIONS.items() if k not in kgmod.NICHT_IM_RECALL}


# ── Jeder heutige Aufrufer bekommt weiter seine Abfrage ──

def _aufrufer_faelle():
    from core import discourse_engine

    faelle = [
        ({"node_type": "space", "collection": "procedural"}, "procedural"),      # brain_chat
        ({"node_type": "event", "collection": "procedural"}, "procedural"),      # brain_chat
        ({"node_type": "concept", "collection": "semantic"}, "semantic"),        # brain_chat
        ({"node_type": "decision_record", "collection": "decisions"}, "decisions"),  # decision_recall
        ({"node_type": "self_trait", "collection": "self"}, "self"),             # decision_self_prior
        ({"collection": "aggregated"}, "aggregated"),                            # Konsolidierer
        ({"node_type": "space"}, "procedural"),                                  # /api/kg/route
        ({"node_type": "event"}, "procedural"),                                  # /api/kg/route
        ({"collection": "episodic_archive"}, "episodic_archive"),                # Archiv ausdruecklich
        ({"collection": "semantic_archive"}, "semantic_archive"),
    ]
    for logisch, node_type, _filter in discourse_engine.SLICE_SOURCES:     # Diskurs-Maschine
        faelle.append(({"collection": logisch, "node_type": node_type}, logisch))
    for logisch in ("episodic", "semantic", "procedural", "state", "artifacts",
                    "aggregated", "mirofish", "decisions", "self"):         # Auswahl der Oberflaeche
        faelle.append(({"collection": logisch}, logisch))
    if "execlog" in kgmod.COLLECTIONS:                                      # execution_log, nur mit Schalter
        faelle.append(({"node_type": kgmod.NT_EXEC_STEP}, "execlog"))
    return faelle


@pytest.mark.parametrize("kwargs,logisch", _aufrufer_faelle())
def test_heutige_aufrufer_fragen_weiter(kwargs, logisch):
    kg = _make_kg()
    kg.search("Stadtfest", **kwargs)
    aufgerufen = [c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list]
    assert aufgerufen == [kgmod.COLLECTIONS[logisch]]


# ── Routen ──

def test_route_kg_search_lehnt_rohe_und_kaputte_namen_mit_leerer_antwort_ab():
    import asyncio
    import json

    from web.routers import introspection

    kg = _make_kg()
    gut = json.loads(asyncio.run(introspection.kg_search(_anfrage(kg), q="Stadtfest", collection="semantic")).body)
    assert [c.kwargs["collection_name"] for c in kg.client.query_points.call_args_list] == [
        kgmod.COLLECTIONS["semantic"]]
    for kwargs in ({"collection": kgmod.COLLECTIONS["semantic"]}, {"collection": "semantic;x"},
                   {"collection": "all"}, {"collection": KARTEN}, {"node_type": "IDEEN_KARTE"}):
        kg = _make_kg()
        antwort = asyncio.run(introspection.kg_search(_anfrage(kg), q="Stadtfest", **kwargs))
        daten = json.loads(antwort.body)
        assert antwort.status_code == 200 and daten["count"] == 0 and daten["hits"] == [], kwargs
        assert set(daten) == set(gut), kwargs                     # gleiche Form wie "keine Treffer"
        assert not kg.client.query_points.called and not kg._embedder.encode.called, kwargs


def test_route_kg_related_fragt_nur_die_positivliste():
    import asyncio

    from web.routers import introspection

    kg = MagicMock()
    kg.client.retrieve.return_value = []
    asyncio.run(introspection.kg_related(_anfrage(kg), point_id="p"))
    gefragt = {c.kwargs["collection_name"] for c in kg.client.retrieve.call_args_list}
    assert gefragt == kgmod.erlaubte_qdrant_namen(mit_archiv=True)


def test_route_kg_related_zweite_sicherung(monkeypatch):
    import asyncio

    from web.routers import introspection

    kg = MagicMock()
    kg.client.retrieve.return_value = []
    monkeypatch.setattr(kgmod, "erlaubte_sammlung", lambda name: KARTEN)
    asyncio.run(introspection.kg_related(_anfrage(kg), point_id="p"))
    assert not kg.client.retrieve.called
