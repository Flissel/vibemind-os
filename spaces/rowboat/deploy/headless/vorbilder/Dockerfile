FROM python:3.12-slim
# Dienst rowboat-vorbilder (Vorbilder-Suche). Bau-Kontext ~/rowboat-headless/vorbilder/ (bauen.ps1): Dockerfile und die
# sechs Module. Kein Modell und keine Schluessel im Image: Dienst- und YouTube-Schluessel kommen zur Laufzeit als nur
# lesende Datei-Mounts (compose.yml). tzdata, weil dem schlanken Image die Zeitzonendaten fehlen.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install --no-cache-dir mcp==1.27.0 tzdata==2025.3
COPY server.py vorbilder_ablage.py vorbilder_seite.py vorbilder_themen.py vorbilder_youtube.py youtube_zahlen.py /opt/vorbilder/
USER 1000:1000
CMD ["python3", "/opt/vorbilder/server.py"]
