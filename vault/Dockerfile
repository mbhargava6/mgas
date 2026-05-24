FROM python:3.11-slim

# Install SoftHSM2 and PKCS#11 tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    softhsm2 \
    libsofthsm2 \
    opensc \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Create data directory
RUN mkdir -p /vault/data

ENV PYTHONPATH=/app
ENV MGAS_ENV=development

EXPOSE 8000

CMD ["uvicorn", "vault.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
