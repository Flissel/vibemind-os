"""marketing-claw MCP-Server — Host-Sidecar auf 127.0.0.1:8130.

WARUM HOST-SIDECAR UND NICHT CONTAINER: Marketing-API (:5510) und
Claude-Shim (:8114) binden loopback; aus einem Container war loopback
des Hosts frueher nicht erreichbar. Der Sidecar sitzt daneben (wie die drei
Bubble-Sidecars). Bis 20.10.2026 band er 0.0.0.0, damit der openclaw-Container
ihn ueber host.docker.internal erreicht - damit stand er auch im LAN offen.
Gemessen 20.10.2026: der Container erreicht ueber host.docker.internal auch einen
nur auf 127.0.0.1 gebundenen Port (Docker Desktop, WSL mirrored). Darum loopback;
MARKETING_CLAW_MCP_HOST=0.0.0.0 stellt das alte Verhalten wieder her.

API-Notiz (gemessen 02.09.2026): Host-Python traegt die 1.x-Reihe des
mcp-Pakets (FastMCP, host/port im Konstruktor); der sales-Container hat
2.0 (MCPServer, host/port in run()). Beide Zweige stehen hier, der
passende gewinnt zur Laufzeit.
"""
import os
import sys
from pathlib import Path

# Startbar sowohl als Modul (python -m spaces.marketing.claw.server) als
# auch als Datei — der Launcher nutzt die Modulform, PKG_ROOT wie ueberall.
PKG_ROOT = next(p.parent for p in Path(__file__).resolve().parents if p.name == "spaces")
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from spaces.marketing.claw import werkzeuge  # noqa: E402

REPO_ROOT = next((p for p in (PKG_ROOT, *PKG_ROOT.parents)
                  if (p / "vibemind-os").is_dir()), PKG_ROOT)

# Schluessel wie die Nachbar-Sidecars: aus der repo-.env nachladen, nie
# ueberschreiben, kein Key-Material im Launcher-Skript.
_ENV_KEYS = ("MARKETING_API_KEY", "MARKETING_PROPOSAL_API_KEY", "MARKETING_AGENT_KEY",
             "ROWBOAT_URL", "ROWBOAT_PROJECT_ID", "ROWBOAT_API_KEY",
             "LAURA_API_URL", "LAURA_TOKEN",
             # Ablage: OHNE SSH-Host schreibt post_ablegen auf den Windows-
             # Rechner, und der Beitrag erreicht sales-claw auf der VM nie.
             "MEDIA_ERZEUGT_SSH_HOST", "MEDIA_ERZEUGT_DIR",
             # Wohin Layout-Vorlagen zur Durchsicht gehen (12.09.2026). Die
             # Adresse gehoert dem Betreiber, nicht dem Code — ohne sie sagt
             # das Werkzeug das klar, statt still an irgendwen zu schicken.
             "MARKETING_PRUEFADRESSE",
             # Newsletter-Anmeldung (21.10.2026): die gedruckte Adresse kommt nie vom Agenten.
             "NEWSLETTER_ANMELDE_ADRESSE", "NEWSLETTER_ANMELDE_EN", "NEWSLETTER_MARKE")


def _load_env_fallback() -> None:
    env_file = REPO_ROOT / ".env"
    if not env_file.exists():
        return
    missing = [k for k in _ENV_KEYS if not os.environ.get(k)]
    if not missing:
        return
    for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        for k in missing:
            if line.startswith(k + "="):
                os.environ[k] = line.split("=", 1)[1].strip().strip('"').strip("'")

WERKZEUGE = (
    werkzeuge.statistik,
    werkzeuge.kampagne_entwerfen,
    werkzeuge.ad_texte_entwerfen,
    werkzeuge.layout_entwerfen,
    werkzeuge.publikum_vorschlagen,
    werkzeuge.posteingang_lesen,
    werkzeuge.kampagnen_auflisten,
    # Qualitaetspruefung vor der Freigabe (Mirofish-Simulation) — teuer und
    # langsam, deshalb nur auf Abruf; sie versendet und genehmigt nichts.
    werkzeuge.kampagne_pruefen,
    # Wissensbasis-Passthrough (Rowboat, nur lesend) — im Sidecar statt als
    # zweiter MCP-Server im Gateway: Container erreichen im Mirrored-Modus
    # kein LAN, und der Bearer-Schluessel bleibt so im Host-Prozess.
    werkzeuge.wissensquellen,
    werkzeuge.wissensquelle,
    werkzeuge.dokumente,
    # Laura-Passthrough (nur lesend): Bewegtbild und Transkript als Beleg.
    # Ohne diese zwei Werkzeuge kannte der Agent nur Text — die Produktvideos
    # lagen ungenutzt daneben (gemessen 04.09.2026).
    werkzeuge.videos,
    werkzeuge.video_transkript,
    # Eine Frage an ALLE Quellen statt Lesen einer einzigen. Rowboat hat keine
    # Suche und seine Chat-Route landet beim memory_responder (gemessen
    # 04.09.2026) — also waehlt der Sidecar selbst aus.
    werkzeuge.wissen_fragen,
    # Die eigene Historie: ohne sie entstand siebenmal dieselbe Aufzaehlung
    # (gemessen 04.09.2026). Liest broadcast_proposals, nicht die
    # gleichnamig wirkenden Publikums-Vorschlaege.
    werkzeuge.entwuerfe_lesen,
    # Ablage fuer fertige Beitraege — NUR nach /media-erzeugt. `/media`
    # gehoert dem Menschen und ist fuer Dienste schreibgeschuetzt; diese
    # Trennung ist Absicht (sales-mcp/medien.py:45-49).
    werkzeuge.post_ablegen,
    # PDF: das erste Format, das sales-claw wirklich anhaengen kann — eine
    # .md liegt im Medienordner und wird von medien_liste nicht mal gezeigt.
    werkzeuge.pdf_erstellen,
    # Inhalt aus der Datenbank, Aussehen als Parameter: dasselbe
    # broadcast_proposal in jedem Layout, ohne den Text neu erzeugen zu
    # lassen. Das ist der Grund, warum die Struktur in draft_channel_params
    # gehoert und nicht als HTML in den Nachrichtenrumpf.
    werkzeuge.entwurf_holen,
    werkzeuge.pdf_aus_entwurf,
    # Layouts sind seit dem 12.09.2026 VORLAGEN, keine fest verdrahteten
    # Tafeln mehr — und eine Vorlage gilt erst nach der Freigabe des
    # Betreibers. Der Agent schlaegt vor und zeigt ein Musterblatt;
    # entscheiden kann nur ein Mensch (die Entscheidungsroute haengt hinter
    # einem Schluessel, den dieser Space nicht kennt).
    werkzeuge.vorlagen_auflisten,
    werkzeuge.vorlage_vorschlagen,
    werkzeuge.vorlage_muster,
    # Die Vorlage geht zur Durchsicht an die Firmenadresse des
    # Betreibers — ueber denselben Weg wie jede andere Nachricht:
    # Versandauftrag, sales-claws Tore, Freigabe durch einen Menschen.
    werkzeuge.vorlage_zur_pruefung_senden,
    # Der EINZIGE Weg nach draussen (Betreiber-Entscheid 12.09.2026): dieser
    # Space versendet nichts mehr selbst, er bittet sales-claw. Gemessen
    # davor: Marketing hat NIE etwas zugestellt (campaign_sends/_openfang/
    # _telegram je 0 Zeilen), sales-claw 25 mal. Spec
    # docs/superpowers/specs/2026-09-12-sales-claw-einziger-versandweg.md.
    werkzeuge.versand_beauftragen,
    werkzeuge.versandauftraege_lesen,
    # Newsletter-Bilder (Spec 2026-09-29-newsletter-bilder): der Agent fragt
    # die Bildplaetze ab und BEAUFTRAGT; erzeugt wird nur im Bild-Arbeiter.
    werkzeuge.newsletter_bildplaetze,
    werkzeuge.newsletter_bild_beauftragen,
    # Podcast (17.10.2026): der Agent beauftragt, gesprochen wird nur im Ton-Arbeiter am PC.
    werkzeuge.podcast_beauftragen,
    werkzeuge.podcast_auftraege,
    # Kampagnenkalender (17.10.2026): lesen und vorschlagen; bestaetigt wird im Pult.
    werkzeuge.geschaeftsfakten,
    werkzeuge.plan_lesen,
    werkzeuge.plan_vorschlagen,
    werkzeuge.kampagnen_offen,
    werkzeuge.kampagne_beitrag_vorschlagen,
    werkzeuge.kampagne_geplant,
    werkzeuge.kampagne_vorschlagen,
    werkzeuge.kampagne_ausschreiben,
    werkzeuge.kampagne_lesen,
    werkzeuge.zielgruppe_zaehlen,
    # Newsletter-Chat (20.10.2026): derselbe Auftrag wie aus dem Editor; ausgefuehrt im Chat-Arbeiter.
    werkzeuge.newsletter_entwuerfe,
    werkzeuge.newsletter_chat,
    werkzeuge.newsletter_chat_stand,
    # Reels (17.10.2026): beauftragen beim Video-Claw; Laura bleibt fuer diesen Agenten lesend.
    werkzeuge.reel_beauftragen,
    werkzeuge.reel_auftraege,
    # Newsletter-Anmeldung (21.10.2026): Aufsteller/Flyer mit QR und Website-Link; Adresse fest aus der Umgebung.
    werkzeuge.newsletter_anmeldung_material,
)

HOST = os.environ.get("MARKETING_CLAW_MCP_HOST", "127.0.0.1")
PORT = int(os.environ.get("MARKETING_CLAW_MCP_PORT", "8130"))


_LOOPBACK = ("127.0.0.1", "localhost", "::1")


def _transport_security():
    """Loopback-Bindung: die mcp-Bibliothek schaltet dann den DNS-Rebinding-Schutz ein und laesst nur
    localhost-Host-Header zu. Der openclaw-Container ruft aber ueber host.docker.internal - am 20.10.2026
    bekam er "Invalid Host header". Schutz bleibt an, host.docker.internal kommt dazu. Bei offener
    Bindung (MARKETING_CLAW_MCP_HOST=0.0.0.0) bleibt es bei der Vorgabe der Bibliothek (None)."""
    if HOST not in _LOOPBACK:
        return None
    from mcp.server.transport_security import TransportSecuritySettings
    hosts = ["127.0.0.1", "localhost", "[::1]", "host.docker.internal"]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"{h}:*" for h in hosts],
        allowed_origins=[f"http://{h}:*" for h in hosts],
    )


def bauen():
    """FastMCP-Server (Host-Python, mcp 1.x): Werkzeuge in Threads, /health, Protokoll nur Warnungen."""
    from mcp.server.fastmcp import FastMCP

    from spaces.marketing.claw.mcp_huelle import gesundheit_anmelden, im_thread

    server = FastMCP("marketing-claw", host=HOST, port=PORT, transport_security=_transport_security(),
                     log_level="WARNING")
    for fn in WERKZEUGE:
        server.tool()(im_thread(fn))
    gesundheit_anmelden(server)
    return server


def main() -> None:
    _load_env_fallback()
    from spaces.marketing.claw.mcp_huelle import gesundheit_anmelden, im_thread
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError:
        bauen().run(transport="streamable-http")
        return
    server = MCPServer("marketing-claw")
    for fn in WERKZEUGE:
        server.tool()(im_thread(fn))
    gesundheit_anmelden(server)
    server.run(transport="streamable-http", host=HOST, port=PORT)


if __name__ == "__main__":
    main()
