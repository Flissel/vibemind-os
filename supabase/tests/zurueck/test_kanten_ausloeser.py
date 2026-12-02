"""Verbindungen (canvas_edges) stossen den Rowboat-Abgleich an.

Prueft ``20261202_canvas_edges_sync_trigger.sql`` gegen ein echtes Wegwerf-Postgres:
Schema-Auszug, Aenderungsbuch (Fixture ``db``), darauf die canvas-sync-Migrationen in
der Reihenfolge columns, triggers, Kanten-Ausloeser. Jede Kanten-Aenderung schreibt fuer
jeden Endpunkt mit Bubble genau eine Zeile in die bestehende ``canvas_sync_outbox``
(operation 'UPDATE'); Worker A rendert daraufhin die Bubble neu.

Laeuft nur mit ``ZURUECK_TEST_DSN`` (siehe conftest); ohne ist dieser Teil NICHT geprueft.
"""
from __future__ import annotations

import uuid
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

from conftest import alle, eine
from hilfen import bubble, idee, kante

MIGRATIONEN = Path(__file__).resolve().parents[2] / "migrations"
SPALTEN = MIGRATIONEN / "20260611_canvas_sync_columns.sql"
AUSLOESER_KARTEN = MIGRATIONEN / "20260611_canvas_sync_triggers.sql"
AUSLOESER_KANTEN = MIGRATIONEN / "20261202_canvas_edges_sync_trigger.sql"
RUECKWEG_KANTEN = MIGRATIONEN / "rueckweg" / "20261202_canvas_edges_sync_trigger_rueckweg.sql"


def _id() -> str:
    return str(uuid.uuid4())


def _einspielen(db, pfad: Path) -> None:
    db.execute(pfad.read_text(encoding="utf-8"))


@pytest.fixture()
def abgleich(db):
    for pfad in (SPALTEN, AUSLOESER_KARTEN, AUSLOESER_KANTEN):
        _einspielen(db, pfad)
    return db


def _outbox_leeren(db) -> None:
    db.execute("DELETE FROM public.canvas_sync_outbox")


def _outbox(db) -> list[dict]:
    return alle(
        db,
        "SELECT node_id, bubble_id, operation, origin, payload FROM public.canvas_sync_outbox "
        "ORDER BY emitted_at, node_id",
    )


def _paare(zeilen: list[dict]) -> list[tuple[str, str]]:
    return sorted((z["node_id"], z["bubble_id"]) for z in zeilen)


@pytest.fixture()
def zwei_bubbles(abgleich):
    """Zwei Bubbles, drei Karten mit Bubble (a, b in der ersten, c in der zweiten)."""
    db = abgleich
    b1, b2 = bubble(db, _id(), "Bubble Eins"), bubble(db, _id(), "Bubble Zwei")
    a, b, c = idee(db, _id(), b1, "Karte A"), idee(db, _id(), b1, "Karte B"), idee(db, _id(), b2, "Karte C")
    _outbox_leeren(db)
    return db, {"b1": b1, "b2": b2, "a": a, "b": b, "c": c}


def test_kante_anlegen_meldet_beide_karten_mit_ihrer_bubble(zwei_bubbles):
    db, k = zwei_bubbles
    kante(db, _id(), k["a"], k["c"])
    zeilen = _outbox(db)
    assert _paare(zeilen) == sorted([(k["a"], k["b1"]), (k["c"], k["b2"])])
    assert {z["operation"] for z in zeilen} == {"UPDATE"}
    assert {z["origin"] for z in zeilen} == {"db"}
    for z in zeilen:
        assert z["payload"]["id"] == z["node_id"]
        assert z["payload"]["linked_idea_id"] == z["bubble_id"]


def test_kante_umhaengen_meldet_alten_und_neuen_endpunkt_ohne_doppel(zwei_bubbles):
    db, k = zwei_bubbles
    kid = kante(db, _id(), k["a"], k["b"])
    _outbox_leeren(db)
    db.execute("UPDATE public.canvas_edges SET to_node_id = %s WHERE id = %s", (k["c"], kid))
    assert _paare(_outbox(db)) == sorted([(k["a"], k["b1"]), (k["b"], k["b1"]), (k["c"], k["b2"])])


def test_kante_aendern_ohne_neue_endpunkte_meldet_jede_karte_einmal(zwei_bubbles):
    db, k = zwei_bubbles
    kid = kante(db, _id(), k["a"], k["b"])
    _outbox_leeren(db)
    db.execute("UPDATE public.canvas_edges SET edge_type = 'anders' WHERE id = %s", (kid,))
    assert _paare(_outbox(db)) == sorted([(k["a"], k["b1"]), (k["b"], k["b1"])])


def test_schleife_auf_dieselbe_karte_meldet_sie_einmal(zwei_bubbles):
    db, k = zwei_bubbles
    kante(db, _id(), k["a"], k["a"])
    assert _paare(_outbox(db)) == [(k["a"], k["b1"])]


def test_kante_loeschen_meldet_beide_endpunkte(zwei_bubbles):
    db, k = zwei_bubbles
    kid = kante(db, _id(), k["b"], k["c"])
    _outbox_leeren(db)
    db.execute("DELETE FROM public.canvas_edges WHERE id = %s", (kid,))
    zeilen = _outbox(db)
    assert _paare(zeilen) == sorted([(k["b"], k["b1"]), (k["c"], k["b2"])])
    assert {z["operation"] for z in zeilen} == {"UPDATE"}


def test_karte_ohne_bubble_bekommt_keinen_eintrag(zwei_bubbles):
    db, k = zwei_bubbles
    lose = idee(db, _id(), None, "Lose Karte")
    _outbox_leeren(db)
    kid = kante(db, _id(), k["a"], lose)
    assert _paare(_outbox(db)) == [(k["a"], k["b1"])]

    _outbox_leeren(db)
    andere_lose = idee(db, _id(), None, "Noch eine lose Karte")
    db.execute("UPDATE public.canvas_edges SET from_node_id = %s WHERE id = %s", (andere_lose, kid))
    # a verliert die Kante (alter Endpunkt mit Bubble), beide losen Karten bleiben aussen vor
    assert _paare(_outbox(db)) == [(k["a"], k["b1"])]

    _outbox_leeren(db)
    db.execute("DELETE FROM public.canvas_edges WHERE id = %s", (kid,))
    assert _outbox(db) == []


def test_karte_loeschen_kaskade_ohne_fehler_und_ohne_kanten_eintrag_fuer_sie(zwei_bubbles):
    db, k = zwei_bubbles
    kante(db, _id(), k["a"], k["c"])
    kante(db, _id(), k["b"], k["a"])
    _outbox_leeren(db)

    db.execute("DELETE FROM public.canvas_nodes WHERE id = %s", (k["a"],))

    assert eine(db, "SELECT count(*) AS n FROM public.canvas_edges")["n"] == 0
    zeilen = _outbox(db)
    # Der Karten-Ausloeser meldet die geloeschte Karte selbst (DELETE) ...
    assert [(z["node_id"], z["operation"]) for z in zeilen if z["node_id"] == k["a"]] == [(k["a"], "DELETE")]
    # ... der Kanten-Ausloeser nur die verbliebenen Endpunkte.
    kanten_zeilen = [z for z in zeilen if z["operation"] == "UPDATE"]
    assert _paare(kanten_zeilen) == sorted([(k["b"], k["b1"]), (k["c"], k["b2"])])


def test_schleifensperre_fs_schreibt_nichts(zwei_bubbles):
    db, k = zwei_bubbles
    with db.transaction():
        db.execute("SELECT set_config('vibemind.sync_origin', 'fs', true)")
        kid = kante(db, _id(), k["a"], k["c"])
        db.execute("UPDATE public.canvas_edges SET to_node_id = %s WHERE id = %s", (k["b"], kid))
        db.execute("DELETE FROM public.canvas_edges WHERE id = %s", (kid,))
    assert _outbox(db) == []

    # ausserhalb der Transaktion gilt die Sperre nicht mehr
    kante(db, _id(), k["a"], k["c"])
    assert len(_outbox(db)) == 2


def test_benachrichtigung_nur_wenn_etwas_geschrieben_wurde(zwei_bubbles):
    db, k = zwei_bubbles
    lose1, lose2 = idee(db, _id(), None, "Lose Eins"), idee(db, _id(), None, "Lose Zwei")
    db.execute("LISTEN vibemind_canvas_sync")
    list(db.notifies(timeout=0.2))  # alte Meldungen verwerfen

    kante(db, _id(), lose1, lose2)
    assert list(db.notifies(timeout=0.5)) == []

    kante(db, _id(), k["a"], k["b"])
    meldungen = list(db.notifies(timeout=1.0, stop_after=1))
    assert [m.channel for m in meldungen] == ["vibemind_canvas_sync"]


def test_migration_zweimal_anwenden(zwei_bubbles):
    db, k = zwei_bubbles
    _einspielen(db, AUSLOESER_KANTEN)
    _einspielen(db, AUSLOESER_KANTEN)
    anzahl = eine(
        db,
        "SELECT count(*) AS n FROM pg_trigger WHERE tgrelid = 'public.canvas_edges'::regclass "
        "AND tgname = 'trg_emit_canvas_edge_sync'",
    )["n"]
    assert anzahl == 1
    kante(db, _id(), k["a"], k["c"])
    assert len(_outbox(db)) == 2


def test_rueckweg_entfernt_ausloeser_und_funktion(zwei_bubbles):
    db, k = zwei_bubbles
    _einspielen(db, RUECKWEG_KANTEN)
    assert eine(
        db,
        "SELECT count(*) AS n FROM pg_trigger WHERE tgname = 'trg_emit_canvas_edge_sync'",
    )["n"] == 0
    assert eine(db, "SELECT to_regprocedure('public.emit_canvas_edge_sync_event()') AS f")["f"] is None
    # Outbox und Karten-Ausloeser bleiben
    assert eine(db, "SELECT to_regclass('public.canvas_sync_outbox') AS t")["t"] is not None
    assert eine(db, "SELECT to_regprocedure('public.emit_canvas_sync_event()') AS f")["f"] is not None

    kid = kante(db, _id(), k["a"], k["c"])
    db.execute("UPDATE public.canvas_edges SET to_node_id = %s WHERE id = %s", (k["b"], kid))
    db.execute("DELETE FROM public.canvas_edges WHERE id = %s", (kid,))
    assert _outbox(db) == []

    _einspielen(db, RUECKWEG_KANTEN)  # zweimal ohne Fehler
