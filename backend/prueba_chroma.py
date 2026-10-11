import chromadb
from pathlib import Path

client = chromadb.PersistentClient(path="chroma_data")

coleccion = client.get_or_create_collection(name="conocimiento")

ids = []
textos = []
metadatos = []

for archivo in sorted(Path("knowledge").glob("*.txt")):
    texto = archivo.read_text(encoding="utf-8").strip()
    if not texto:
        continue  # salta archivos vacíos
    ids.append(archivo.stem)
    textos.append(texto)
    metadatos.append({"documento": archivo.name})
if not ids:
    print("No encontré documentos con contenido en knowledge/")
    raise SystemExit(1)
coleccion.upsert(ids=ids, documents=textos, metadatas=metadatos)
print(f"Documentos cargados: {coleccion.count()}")

consultas = [
    "host contactó 152 puertos distintos con SYN sin respuesta en 10 segundos",
    "mucho tráfico hacia un solo puerto, paquetes grandes, copia de seguridad",
    "anomalía en el backend, host protegido",
]
for consulta in consultas:
    resultado = coleccion.query(query_texts=[consulta], n_results=2)
    print(f"\nConsulta: {consulta}")
    print("Más parecidos:", resultado["ids"][0])