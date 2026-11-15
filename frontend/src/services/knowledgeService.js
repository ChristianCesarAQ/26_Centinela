import { apiClient } from "../api/apiClient";

export async function getDocuments() {
  const result = await apiClient.knowledge.documents.list();
  return result.items;
}

export function getDocument(docId) {
  return apiClient.knowledge.documents.get(docId);
}

export function createDocument({ id, text }, { csrfToken }) {
  return apiClient.knowledge.documents.create({ id, text }, csrfToken);
}

export function updateDocument(docId, text, { csrfToken }) {
  return apiClient.knowledge.documents.update(docId, text, csrfToken);
}

export function deleteDocument(docId, { csrfToken }) {
  return apiClient.knowledge.documents.delete(docId, csrfToken);
}

export function reindexKnowledge({ csrfToken }) {
  return apiClient.knowledge.reindex(csrfToken);
}
