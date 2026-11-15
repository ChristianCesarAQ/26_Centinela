import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../auth/useAuth";
import {
  createDocument,
  deleteDocument,
  getDocument,
  getDocuments,
  reindexKnowledge,
  updateDocument,
} from "../services/knowledgeService";

export function useKnowledge() {
  const { csrfToken } = useAuth();
  const [documents, setDocuments] = useState([]);
  const [selectedDoc, setSelectedDoc] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [actionError, setActionError] = useState(null);

  const refreshList = useCallback(async () => {
    setError(null);
    try {
      const items = await getDocuments();
      setDocuments(items);
    } catch (err) {
      setError(err.message || "No se pudo cargar la base de conocimiento.");
    }
  }, []);

  useEffect(() => {
    let ignore = false;

    getDocuments()
      .then((items) => {
        if (!ignore) {
          setDocuments(items);
          setError(null);
        }
      })
      .catch((err) => {
        if (!ignore) {
          setError(err.message || "No se pudo cargar la base de conocimiento.");
        }
      })
      .finally(() => {
        if (!ignore) {
          setLoading(false);
        }
      });

    return () => {
      ignore = true;
    };
  }, []);

  const selectDocument = useCallback(async (docId) => {
    if (!docId) {
      setSelectedDoc(null);
      return;
    }
    setLoadingDetail(true);
    setActionError(null);
    try {
      const detail = await getDocument(docId);
      setSelectedDoc(detail);
    } catch (err) {
      setActionError(err.message || "No se pudo abrir el documento.");
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  const saveNew = useCallback(
    async ({ id, text }) => {
      setBusy(true);
      setActionError(null);
      try {
        const created = await createDocument({ id, text }, { csrfToken });
        await refreshList();
        setSelectedDoc(created);
        return true;
      } catch (err) {
        setActionError(err.message || "No se pudo crear el documento.");
        return false;
      } finally {
        setBusy(false);
      }
    },
    [csrfToken, refreshList],
  );

  const saveEdit = useCallback(
    async (docId, text) => {
      setBusy(true);
      setActionError(null);
      try {
        const updated = await updateDocument(docId, text, { csrfToken });
        await refreshList();
        setSelectedDoc(updated);
        return true;
      } catch (err) {
        setActionError(err.message || "No se pudo actualizar el documento.");
        return false;
      } finally {
        setBusy(false);
      }
    },
    [csrfToken, refreshList],
  );

  const remove = useCallback(
    async (docId) => {
      setBusy(true);
      setActionError(null);
      try {
        await deleteDocument(docId, { csrfToken });
        if (selectedDoc?.id === docId) setSelectedDoc(null);
        await refreshList();
        return true;
      } catch (err) {
        setActionError(err.message || "No se pudo eliminar el documento.");
        return false;
      } finally {
        setBusy(false);
      }
    },
    [csrfToken, refreshList, selectedDoc],
  );

  const reindex = useCallback(async () => {
    setBusy(true);
    setActionError(null);
    try {
      await reindexKnowledge({ csrfToken });
      await refreshList();
      return true;
    } catch (err) {
      setActionError(err.message || "No se pudo reindexar la base de conocimiento.");
      return false;
    } finally {
      setBusy(false);
    }
  }, [csrfToken, refreshList]);

  return {
    documents,
    selectedDoc,
    loading,
    loadingDetail,
    busy,
    error,
    actionError,
    clearActionError: () => setActionError(null),
    selectDocument,
    saveNew,
    saveEdit,
    remove,
    reindex,
  };
}
