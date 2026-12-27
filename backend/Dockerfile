FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Las dependencias de mayor tamaño ocupan capas propias para que la caché las conserve
# cuando cambia o falla una posterior.
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu torch==2.14.1+cpu
RUN pip install --no-cache-dir chromadb==1.5.9
RUN pip install --no-cache-dir sentence-transformers==6.1.0

# El modelo de embeddings se incorpora a la imagen para que el contenedor no dependa de
# servicios externos en ejecución (ver HF_HUB_OFFLINE en docker-compose.yml). Precede a la
# copia del código para que modificarlo no obligue a descargarlo de nuevo.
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
