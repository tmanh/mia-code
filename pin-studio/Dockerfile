FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIN_STUDIO_BIND=0.0.0.0 \
    PIN_STUDIO_DATA=/var/data/pin-studio \
    PORT=8765

RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py web_access.py editorial_templates.py template_photos.py ./
COPY static ./static

EXPOSE 8765
CMD ["python", "server.py"]
