# Image der Abrechnung (Preisliste und Angebot). Build-Kontext ist die Repo-Wurzel, weil der Dienst
# spaces/__init__.py und den Einlass des Zugangsdienstes braucht (docker-compose.yml: context ../..,
# dockerfile spaces/abrechnung/Dockerfile). Gebaut wird nur auf dem Mini-PC:
#   ABRECHNUNG_TAG=<git-kurz-sha> docker compose build abrechnung
# Die Module stehen einzeln da: beispiel.py, tests/ und deploy/db_abrechnung.py kommen nicht hinein.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app \
    ABRECHNUNG_HOST=127.0.0.1 \
    ABRECHNUNG_PORT=8176

# Eigene UID unter spaces/ (vergeben: 10001 event_management, 10002 auftragsbuch, 10003 zugang).
RUN groupadd --system --gid 10004 abrechnung \
    && useradd --system --uid 10004 --gid abrechnung --no-create-home --shell /usr/sbin/nologin abrechnung

WORKDIR /app
COPY spaces/abrechnung/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt && rm /tmp/requirements.txt

COPY spaces/__init__.py /app/spaces/__init__.py
# Aus dem Zugangsdienst nur der Einlass und vertrauen.py, das er laedt.
COPY spaces/zugang/__init__.py spaces/zugang/einlass.py spaces/zugang/vertrauen.py /app/spaces/zugang/
COPY spaces/abrechnung/__init__.py spaces/abrechnung/auftraege.py spaces/abrechnung/aussteller.py \
     spaces/abrechnung/beleg.py spaces/abrechnung/dienst.py spaces/abrechnung/druck.py \
     spaces/abrechnung/einstellungen.py spaces/abrechnung/geld.py \
     spaces/abrechnung/modell.py spaces/abrechnung/pg_speicher.py spaces/abrechnung/pm_leser.py \
     spaces/abrechnung/quellen.py spaces/abrechnung/rechte.py spaces/abrechnung/regeln.py \
     spaces/abrechnung/sales_leser.py spaces/abrechnung/speicher.py spaces/abrechnung/zutritt.py \
     /app/spaces/abrechnung/
COPY spaces/abrechnung/web/ /app/spaces/abrechnung/web/
# Einspielen und Proben laufen aus demselben Abbild.
COPY spaces/abrechnung/deploy/__init__.py spaces/abrechnung/deploy/einspielen.py \
     spaces/abrechnung/deploy/speicher_probe.py spaces/abrechnung/deploy/rauchprobe.py \
     spaces/abrechnung/deploy/quellen_probe.py /app/spaces/abrechnung/deploy/

USER abrechnung
EXPOSE 8176
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8176/gesund', timeout=4)"]
CMD ["python", "-m", "spaces.abrechnung.dienst"]
