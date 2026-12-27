"""API de administración de la base de conocimiento.

La consulta está abierta a cualquier usuario autenticado. Los cambios se reservan a
administradores porque los documentos forman parte del contexto que recibe el agente.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.auth.dependencies import require_admin_csrf, require_user
from app.rag import KnowledgeBase
from app.rag.store import DocumentExists, DocumentNotFound, InvalidDocument, LastDocument

from .knowledge_schemas import (
    DocumentCreate,
    DocumentDetail,
    DocumentList,
    DocumentUpdate,
)

log = logging.getLogger("app.api.knowledge")

router = APIRouter(prefix="/knowledge", tags=["conocimiento"])


def _kb(request: Request) -> KnowledgeBase:
    kb = request.app.state.kb
    if kb is None:
        raise HTTPException(status_code=503, detail="RAG no disponible temporalmente")
    return kb


def _unavailable(error: Exception) -> HTTPException:
    """Registra la causa y devuelve al cliente un error sin detalles internos."""
    log.error("No se pudo actualizar la base de conocimiento: %s", error)
    return HTTPException(
        status_code=503, detail="No se pudo actualizar la base de conocimiento"
    )


@router.get("/documents", response_model=DocumentList, dependencies=[Depends(require_user)])
def list_documents(request: Request):
    items = _kb(request).list_documents()
    return {"items": items, "total": len(items)}


@router.get(
    "/documents/{doc_id}", response_model=DocumentDetail, dependencies=[Depends(require_user)]
)
def get_document(doc_id: str, request: Request):
    document = _kb(request).get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return document


@router.post(
    "/documents",
    response_model=DocumentDetail,
    status_code=201,
    dependencies=[Depends(require_admin_csrf)],
)
def create_document(body: DocumentCreate, request: Request):
    kb = _kb(request)
    try:
        kb.add_document(body.id, body.text)
    except DocumentExists:
        raise HTTPException(
            status_code=409, detail="Ya existe un documento con ese identificador"
        ) from None
    except InvalidDocument as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise _unavailable(error) from error
    return kb.get_document(body.id)


@router.put(
    "/documents/{doc_id}",
    response_model=DocumentDetail,
    dependencies=[Depends(require_admin_csrf)],
)
def update_document(doc_id: str, body: DocumentUpdate, request: Request):
    kb = _kb(request)
    try:
        kb.update_document(doc_id, body.text)
    except DocumentNotFound:
        raise HTTPException(status_code=404, detail="Documento no encontrado") from None
    except InvalidDocument as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise _unavailable(error) from error
    return kb.get_document(doc_id)


@router.delete("/documents/{doc_id}", status_code=204, dependencies=[Depends(require_admin_csrf)])
def delete_document(doc_id: str, request: Request):
    try:
        _kb(request).delete_document(doc_id)
    except DocumentNotFound:
        raise HTTPException(status_code=404, detail="Documento no encontrado") from None
    except LastDocument:
        raise HTTPException(
            status_code=409, detail="No se puede eliminar el último documento"
        ) from None
    except InvalidDocument as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise _unavailable(error) from error
    return Response(status_code=204)


@router.post("/reindex", dependencies=[Depends(require_admin_csrf)])
def reindex(request: Request):
    kb = _kb(request)
    try:
        kb.rebuild_index()
    except Exception as error:
        raise _unavailable(error) from error
    return kb.status()
