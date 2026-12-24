export type IngestionAcceptedResponse = {
  document: {
    id: string;
    title: string;
    source_type: string;
    status: string;
  } | null;
  job: {
    id: string;
    status: string;
  };
};

export type ParsedDocument = {
  id: string;
  filename?: string;
  text: string;
  metadata: {
    filename?: string;
    title?: string | null;
    mime_type?: string | null;
    size_bytes?: number | null;
    sha256?: string | null;
    extra: Record<string, unknown>;
  };
  content: Array<{
    element_id: string;
    kind: string;
    text?: string;
    page_number?: number | null;
    section?: string | null;
    extraction_method?: string | null;
    extraction_confidence?: number | null;
    provenance: Record<string, unknown>;
  }>;
  tables: Array<{
    element_id: string;
    name?: string | null;
    headers: string[];
    rows: unknown[][];
  }>;
  links: Array<{
    element_id: string;
    text: string;
    url: string;
    title?: string | null;
    page_number?: number | null;
    extraction_method?: string | null;
    provenance: Record<string, unknown>;
  }>;
  images: Array<{
    element_id: string;
    path?: string | null;
    width?: number | null;
    height?: number | null;
  }>;
};

async function readError(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
  } catch {
    // Fall through to the status text.
  }
  return `Request failed (${response.status})`;
}

export async function uploadDocument(file: File): Promise<IngestionAcceptedResponse> {
  const form = new FormData();
  form.append("file", file);

  const response = await fetch("/api/backend/v1/ingestion/upload", {
    method: "POST",
    headers: {
      "X-Tenant-ID": "default",
      "X-Actor-ID": "frontend",
    },
    body: form,
  });

  if (!response.ok) throw new Error(await readError(response));
  return response.json();
}

export async function parseDocumentPreview(file: File): Promise<ParsedDocument> {
  const form = new FormData();
  form.append("file", file);

  const response = await fetch("/api/backend/v1/ingestion/parse-preview", {
    method: "POST",
    headers: {
      "X-Tenant-ID": "default",
    },
    body: form,
  });

  if (!response.ok) throw new Error(await readError(response));
  return response.json();
}
