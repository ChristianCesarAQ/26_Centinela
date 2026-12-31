FROM python:3.15-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# El volumen hereda este propietario al crearse, por lo que el servicio no necesita root.
RUN useradd --system --uid 10001 containment && install -d -o containment /data
USER containment
VOLUME /data

ENV PYTHONUNBUFFERED=1
EXPOSE 8000

CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
