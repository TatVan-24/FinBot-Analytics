const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;
if (!API_BASE_URL) {
  throw new Error("VITE_API_BASE_URL is not configured");
}
export const APP_ENV = import.meta.env.MODE;
export const APP_ENV_LABEL = {
  development: "Development",
  production: "Production",
}[APP_ENV] || APP_ENV;

async function requestJson(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, options);

  if (!response.ok) {
    let message = `Request failed (${response.status})`;

    try {
      const body = await response.json();
      message = body.error?.message || message;
      const error = new Error(message);
      error.details = body.error?.details || null;
      throw error;
    } catch (error) {
      if (error instanceof Error && error.details) throw error;
      // Keep the HTTP error message when the response isn't JSON.
    }

    throw new Error(message);
  }

  return response.json();
}

export function checkBackendHealth() {
  return requestJson("/health");
}

export function getGoldMarket() {
  return requestJson("/market/gold");
}

export function getStockIndices() {
  return requestJson("/market/stocks/indices");
}

export function getCryptoMarkets() {
  return requestJson("/market/crypto");
}

export function getStock(symbol) {
  return requestJson(`/market/stocks/${encodeURIComponent(symbol)}`);
}

export function getCrypto(symbol) {
  return requestJson(`/market/crypto/${encodeURIComponent(symbol)}`);
}

export function getStockMarket(symbol) {
  return requestJson(`/market/stocks/${encodeURIComponent(symbol)}`);
}

export function getCryptoMarket(symbol) {
  return requestJson(`/market/crypto/${encodeURIComponent(symbol)}`);
}

export function getGoldHistory(range) {
  return requestJson(`/market/gold/history?range=${range}`);
}

export function getStockIndexHistory(symbol, range) {
  return requestJson(
    `/market/stocks/indices/${encodeURIComponent(symbol)}/history?range=${range}`
  );
}

export function getCryptoHistory(symbol, range) {
  return requestJson(
    `/market/crypto/${encodeURIComponent(symbol)}/history?range=${range}`
  );
}

export function getMarketNews({
  search = "",
  category = "",
  page = 1,
  pageSize = 3,
} = {}) {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });

  if (search.trim()) {
    params.set("search", search.trim());
  }

  if (category) {
    params.set("category", category);
  }

  return requestJson(`/market/news?${params.toString()}`);
}

export function getHotNews(limit = 5) {
  return requestJson(`/market/news/hot?limit=${limit}`);
}

// Documents API

export function getDocuments({
  search = "",
  fileExtension = "",
  status = "",
} = {}) {
  const params = new URLSearchParams();

  if (search.trim()) {
    params.set("search", search.trim());
  }

  if (fileExtension) {
    params.set("file_extension", fileExtension);
  }

  if (status) {
    params.set("status", status);
  }

  const query = params.toString();

  return requestJson(`/documents${query ? `?${query}` : ""}`);
}

export function getDocument(documentId) {
  return requestJson(`/documents/${encodeURIComponent(documentId)}`);
}

export function uploadDocument(file) {
  const formData = new FormData();
  formData.append("file", file);

  return requestJson("/documents", {
    method: "POST",
    body: formData,
  });
}

export function requestDocumentDeletionConfirmation(documentId) {
  return requestJson(`/documents/${encodeURIComponent(documentId)}/deletion-confirmation`, {
    method: "POST",
  });
}

export function cancelDocumentDeletionConfirmation(documentId, lockToken) {
  return requestJson(`/documents/${encodeURIComponent(documentId)}/deletion-confirmation`, {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lock_token: lockToken }),
  });
}

export function deleteDocument(documentId, lockToken) {
  return requestJson(`/documents/${encodeURIComponent(documentId)}`, {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lock_token: lockToken }),
  });
}

export function getDeletionOperations() {
  return requestJson("/documents/deletion-operations");
}

export function getDeletionOperation(operationId) {
  return requestJson(`/documents/deletion-operations/${encodeURIComponent(operationId)}`);
}

export function retryDeletionOperation(operationId) {
  return requestJson(`/documents/deletion-operations/${encodeURIComponent(operationId)}/retry`, {
    method: "POST",
  });
}

// Reports API

export function getReportCategories() {
  return requestJson("/reports/categories");
}

export function getReports({
  search = "",
  category = "",
  status = "",
  type = "",
} = {}) {
  const params = new URLSearchParams();

  if (search.trim()) {
    params.set("search", search.trim());
  }

  if (category && category !== "All categories") {
    params.set("category", category);
  }

  if (status) {
    params.set("status", status.toLowerCase());
  }

  if (type) {
    params.set("type", type.toUpperCase());
  }

  const query = params.toString();

  return requestJson(`/reports${query ? `?${query}` : ""}`);
}


export function getReport(reportId) {
  return requestJson(`/reports/${encodeURIComponent(reportId)}`);
}

export function createReport(report) {
  return requestJson("/reports", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(report),
  });
}

export function deleteReport(reportId) {
  return requestJson(`/reports/${encodeURIComponent(reportId)}`, {
    method: "DELETE",
  });
}


// Conversations API

// Analyze uses one persistent conversation per user.
export function getCurrentConversation() {
  return requestJson("/conversations/current");
}

export function resetCurrentContext() {
  return requestJson("/conversations/current/reset-context", {
    method: "POST",
  });
}

export function createMessage(conversationId, {
  role,
  content,
  attachments = [],
  metadata = {},
}) {
  return requestJson(
    `/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        role,
        content,
        attachments,
        metadata,
      }),
    }
  );
}

export function getCurrentProcessingGate() {
  return requestJson("/conversations/current/processing-gate");
}
