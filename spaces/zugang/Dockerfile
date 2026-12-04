# Image des Zugangsdienstes (Organisationen, Mitglieder, Schluessel, Regeln, Auskunft).
# Build-Kontext ist die Repo-Wurzel, weil der Dienst spaces/__init__.py braucht
# (docker-compose.yml: context ../.., dockerfile spaces/zugang/Dockerfile). Gebaut wird nur auf
# dem Mini-PC:
#   ZUGANG_TAG=<git-kurz-sha> docker compose build zugang
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app \
    ZUGANG_HOST=127.0.0.1 \
    ZUGANG_PORT=8173

RUN groupadd --system --gid 10003 zugang \
    && useradd --system --uid 10003 --gid zugang --no-create-home --shell /usr/sbin/nologin zugang

WORKDIR /app
COPY spaces/zugang/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt && rm /tmp/requirements.txt

COPY spaces/__init__.py /app/spaces/__init__.py
COPY spaces/zugang/*.py /app/spaces/zugang/
COPY spaces/zugang/web/ /app/spaces/zugang/web/
# Die Proben (Supabase, Speicher, Rauchprobe) laufen aus demselben Abbild.
COPY spaces/zugang/deploy/__init__.py spaces/zugang/deploy/supabase_probe.py \
     spaces/zugang/deploy/speicher_probe.py spaces/zugang/deploy/rauchprobe.py /app/spaces/zugang/deploy/

USER zugang
EXPOSE 8173
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8173/gesund', timeout=4)"]
CMD ["python", "-m", "spaces.zugang.dienst"]
