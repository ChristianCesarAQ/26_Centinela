FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends tcpdump libpcap-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# El modelo se entrena al construir la imagen, a partir de la línea base versionada. Así
# se genera con la misma versión de scikit-learn que lo carga y no es necesario
# distribuir un binario serializado.
RUN python train_model.py

ENV PYTHONUNBUFFERED=1

CMD ["python", "sensor.py"]
