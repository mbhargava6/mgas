FROM python:3.11

# System deps for OCR
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    poppler-utils \
    libgl1-mesa-glx \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Download spaCy model — try transformer first, fall back to lg
RUN python -m spacy download en_core_web_lg || true
RUN python -m spacy download en_core_web_trf || true

COPY . .

ENV PYTHONPATH=/app
ENV GAZETTEER_DIR=/gazetteers

EXPOSE 8001

CMD ["uvicorn", "worker.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
