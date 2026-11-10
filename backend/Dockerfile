FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Se instalan en capas separadas para que Docker conserve cada dependencia
# pesada si una capa posterior falla durante el build.
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu torch==2.14.1+cpu
RUN pip install --no-cache-dir chromadb==1.5.9
RUN pip install --no-cache-dir sentence-transformers==6.1.0

# Modelo de embeddings elegido en rag_eval/. Se descarga al construir la imagen
# para que el contenedor funcione sin acceso a Internet (ver HF_HUB_OFFLINE en
# docker-compose.yml). Va antes de copiar el código para que cambiar el código
# no vuelva a descargar el modelo.
ARG RAG_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
ENV RAG_MODEL=${RAG_MODEL}
RUN python -c "import os; from sentence_transformers import SentenceTransformer; SentenceTransformer(os.environ['RAG_MODEL'], device='cpu')"

COPY knowledge/ ./knowledge/
COPY app/ ./app/
COPY inventory.json ./
COPY alembic.ini ./
COPY alembic/ ./alembic/
COPY entrypoint.sh ./
RUN chmod +x entrypoint.sh

EXPOSE 8000

CMD ["./entrypoint.sh"]
