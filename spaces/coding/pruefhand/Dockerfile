FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY . /app/spaces/coding/pruefhand/
RUN touch /app/spaces/__init__.py /app/spaces/coding/__init__.py \
    && useradd -m pruefer && mkdir -p /pruefung && chown pruefer /pruefung
USER pruefer
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
EXPOSE 8790
CMD ["python", "-m", "spaces.coding.pruefhand.server"]
