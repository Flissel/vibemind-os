# Image des Portfolio-Space. Build-Kontext ist die Repo-Wurzel, weil der Dienst spaces/__init__.py, den Einlass des
# Zugangsdienstes und das gemeinsame Chatfenster braucht (docker-compose.yml: context ../.., dockerfile
# spaces/portfolio/Dockerfile). Gebaut wird nur auf dem Mini-PC:
#   PORTFOLIO_TAG=<git-kurz-sha> docker compose build portfolio
# Die Module stehen einzeln da: beispiel.py, tests/ und deploy/db_portfolio.py kommen nicht hinein.
#
# Der Port steht nicht im Repo: Er kommt als Build-Argument PORTFOLIO_PORT (Compose reicht ihn aus ./.env weiter,
# Wert aus vibemind.config.json, Eintrag portfolio). Ohne ihn bricht der Bau ab, bevor etwas kopiert wird. EXPOSE
# setzt das Argument ein; der Healthcheck liest PORTFOLIO_PORT erst zur Laufzeit aus der Umgebung des Containers.
FROM python:3.12-slim

ARG PORTFOLIO_PORT

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app \
    PORTFOLIO_HOST=127.0.0.1 \
    PORTFOLIO_PORT=${PORTFOLIO_PORT}

RUN case "${PORTFOLIO_PORT}" in ''|*[!0-9]*) echo "PORTFOLIO_PORT fehlt (vibemind.config.json, Eintrag portfolio)" >&2; exit 1;; esac

# Eigene UID unter spaces/: tests/test_deploy.py prueft, dass kein anderes Dockerfile dort sie nutzt.
RUN groupadd --system --gid 10005 portfolio \
    && useradd --system --uid 10005 --gid portfolio --no-create-home --shell /usr/sbin/nologin portfolio

WORKDIR /app
COPY spaces/portfolio/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt && rm /tmp/requirements.txt

COPY spaces/__init__.py /app/spaces/__init__.py
# Aus dem Zugangsdienst nur der Einlass und vertrauen.py, das er laedt.
COPY spaces/zugang/__init__.py spaces/zugang/einlass.py spaces/zugang/vertrauen.py /app/spaces/zugang/
# Das gemeinsame Chatfenster <vm-chat>; dienst.VM_CHAT sucht es unter <Wurzel>/spaces/coding/seite/.
COPY spaces/coding/seite/vm-chat.js /app/spaces/coding/seite/vm-chat.js
COPY spaces/portfolio/__init__.py spaces/portfolio/abo.py spaces/portfolio/abo_pruefer.py \
     spaces/portfolio/auskunft.py spaces/portfolio/bewertung.py spaces/portfolio/dienst.py \
     spaces/portfolio/dienst_auskunft.py spaces/portfolio/dienst_eingang.py spaces/portfolio/dienst_gespraech.py \
     spaces/portfolio/dienst_plan.py spaces/portfolio/dienst_rang.py spaces/portfolio/dienst_verwaltung.py \
     spaces/portfolio/eingang.py spaces/portfolio/einstellungen.py spaces/portfolio/felder.py \
     spaces/portfolio/fortschritt.py spaces/portfolio/gespraech.py spaces/portfolio/kapazitaet.py \
     spaces/portfolio/lauf.py spaces/portfolio/modell.py spaces/portfolio/pg_speicher.py spaces/portfolio/plan.py \
     spaces/portfolio/pruefung.py spaces/portfolio/rang.py spaces/portfolio/raster.py spaces/portfolio/rechte.py \
     spaces/portfolio/speicher.py spaces/portfolio/verwalten.py spaces/portfolio/zutritt.py \
     /app/spaces/portfolio/
COPY spaces/portfolio/web/ /app/spaces/portfolio/web/
# Die Proben laufen aus demselben Abbild.
COPY spaces/portfolio/deploy/__init__.py spaces/portfolio/deploy/speicher_probe.py \
     spaces/portfolio/deploy/rauchprobe.py \
     /app/spaces/portfolio/deploy/

USER portfolio
EXPOSE ${PORTFOLIO_PORT}
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request as u; u.urlopen('http://127.0.0.1:' + os.environ['PORTFOLIO_PORT'] + '/gesund', timeout=4)"]
CMD ["python", "-m", "spaces.portfolio.dienst"]
