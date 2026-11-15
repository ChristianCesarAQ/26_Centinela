FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends tcpdump libpcap-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# models/ no se versiona: el modelo se entrena aquí desde el baseline versionado
# (data/baseline.jsonl), con la misma versión de scikit-learn que lo carga.
RUN python train_model.py

ENV PYTHONUNBUFFERED=1

CMD ["python", "sensor.py"]
