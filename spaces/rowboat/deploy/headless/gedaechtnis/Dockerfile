FROM python:3.12-slim
# Dienst rowboat-gedaechtnis: Hindsight zieht aus freigegebenen Notizen kurze Fakten. Bau-Kontext
# ~/rowboat-headless/gedaechtnis/ (bauen.ps1 -NurGedaechtnis): Dockerfile, requirements.txt, constraints.txt, start.sh.
# Kein Modell im Image: das Sprachmodell (Haiku) erreicht der Dienst nur ueber den eigenen Abo-Zugang
# rowboat-gedaechtnis-shim, die zwei Hilfsmodelle werden als Dateien von aussen eingehaengt (README).
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# procps (ps): das Hilfsprogramm der eingebauten Datenbank (pg0) erkennt seinen laufenden Server ueber
# "ps -p <pid> -o comm=". Fehlt ps, meldet es ihn als gestoppt, und Hindsight bricht den Start ab
# ("pg0 reported a start but returned no connection URI"; Probe am Mini-PC 26.12.2026).
RUN apt-get update && apt-get install -y --no-install-recommends procps && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/gedaechtnis
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY start.sh /usr/local/bin/gedaechtnis-start
RUN chmod 0755 /usr/local/bin/gedaechtnis-start
# uid 1000 = debian auf der VM: der Datenordner ~/rowboat-headless/gedaechtnis-daten gehoert debian.
# Die eingebaute Datenbank startet nicht als root, und ihr initdb verlangt zur Nummer einen Benutzer-Eintrag
# (sonst: "could not look up effective user ID 1000"). HOME setzt start.sh auf den Datenordner.
RUN groupadd --gid 1000 gedaechtnis && useradd --uid 1000 --gid 1000 --no-create-home --home-dir /daten/home --shell /usr/sbin/nologin gedaechtnis
USER 1000:1000
ENTRYPOINT ["/usr/local/bin/gedaechtnis-start"]
CMD ["hindsight-api"]
