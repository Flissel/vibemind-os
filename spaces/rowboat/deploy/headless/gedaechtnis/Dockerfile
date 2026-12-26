FROM python:3.12-slim
# Dienst rowboat-gedaechtnis: Hindsight zieht aus freigegebenen Notizen kurze Fakten. Bau-Kontext
# ~/rowboat-headless/gedaechtnis/ (bauen.ps1 -NurGedaechtnis): Dockerfile, requirements.txt, constraints.txt, start.sh.
# Kein Modell im Image: das Sprachmodell (Haiku) erreicht der Dienst nur ueber den eigenen Abo-Zugang
# rowboat-gedaechtnis-shim, die zwei Hilfsmodelle werden als Dateien von aussen eingehaengt (README).
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /opt/gedaechtnis
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY start.sh /usr/local/bin/gedaechtnis-start
RUN chmod 0755 /usr/local/bin/gedaechtnis-start
# uid 1000 = debian auf der VM: der Datenordner ~/rowboat-headless/gedaechtnis-daten gehoert debian.
# Die eingebaute Datenbank startet nicht als root.
USER 1000:1000
ENTRYPOINT ["/usr/local/bin/gedaechtnis-start"]
CMD ["hindsight-api"]
