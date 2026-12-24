 "use client";

import { useRef, useState } from "react";
import type { ChangeEvent, DragEvent } from "react";
import {
  IngestionAcceptedResponse,
  ParsedDocument,
  parseDocumentPreview,
  uploadDocument,
} from "@/services/api/ingestion";

type ProcessState =
  | { type: "idle" }
  | { type: "loading"; filename: string }
  | { type: "error"; message: string }
  | {
      type: "success";
      filename: string;
      uploaded: IngestionAcceptedResponse;
      parsed: ParsedDocument;
    };

const acceptedExtensions = [
  ".pdf",
  ".docx",
  ".xlsx",
  ".pptx",
  ".html",
  ".htm",
  ".txt",
  ".md",
  ".markdown",
  ".png",
  ".jpg",
  ".jpeg",
  ".tif",
  ".tiff",
  ".webp",
];

export default function HomePage() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<ProcessState>({ type: "idle" });
  const [dragging, setDragging] = useState(false);

  async function processFile(file: File) {
    setState({ type: "loading", filename: file.name });
    try {
      const [uploaded, parsed] = await Promise.all([
        uploadDocument(file),
        parseDocumentPreview(file),
      ]);
      setState({ type: "success", filename: file.name, uploaded, parsed });
    } catch (error) {
      setState({
        type: "error",
        message: error instanceof Error ? error.message : "Upload failed",
      });
    }
  }

  function handleInput(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) void processFile(file);
    event.target.value = "";
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (file) void processFile(file);
  }

  const parsed = state.type === "success" ? state.parsed : null;
  const extra = parsed?.metadata.extra ?? {};
  const status =
    typeof extra.extraction_status === "string"
      ? extra.extraction_status
      : "unknown";
  const parser =
    typeof extra.parser_used === "string" ? extra.parser_used : "Not reported";
  const warnings = Array.isArray(extra.warnings)
    ? extra.warnings.filter((warning): warning is string => typeof warning === "string")
    : [];
  const pageCount =
    typeof extra.page_count === "number" ? extra.page_count : null;

  return (
    <main className="app-shell">
      <aside className="sidebar" aria-label="Application navigation">
        <button className="icon-button brand" aria-label="New ingestion">
          <span>R</span>
        </button>
        <button className="icon-button" aria-label="Documents" title="Documents">
          <span className="document-icon" />
        </button>
      </aside>

      <section className="workspace">
        <header className="topbar">
          <button className="model-button" type="button">
            Enterprise RAG <span className="chevron">⌄</span>
          </button>
          <button className="avatar" type="button" aria-label="Account">
            S
          </button>
        </header>

        <div className="content">
          {state.type === "idle" && (
            <div className="idle-copy">
              <h1>What can we extract today?</h1>
              <p>Upload a document to test ingestion and parsing.</p>
            </div>
          )}

          {state.type === "error" && (
            <div className="error-banner" role="alert">
              <span className="error-dot" />
              <div>
                <strong>Processing could not be completed</strong>
                <p>{state.message}</p>
              </div>
              <button type="button" onClick={() => setState({ type: "idle" })}>
                Dismiss
              </button>
            </div>
          )}

          {parsed && state.type === "success" && (
            <section className="result-card" aria-live="polite">
              <div className="result-heading">
                <div>
                  <div className="eyebrow">Extraction result</div>
                  <h2>{state.filename}</h2>
                </div>
                <span className={`status-badge ${status}`}>{status}</span>
              </div>

              <div className="metric-grid">
                <div className="metric">
                  <span>Parser</span>
                  <strong>{parser}</strong>
                </div>
                <div className="metric">
                  <span>Pages / slides</span>
                  <strong>{pageCount ?? "—"}</strong>
                </div>
                <div className="metric">
                  <span>Elements</span>
                  <strong>{parsed.content.length}</strong>
                </div>
                <div className="metric">
                  <span>Tables</span>
                  <strong>{parsed.tables.length}</strong>
                </div>
              </div>

              <div className="ids">
                <div>
                  <span>Document ID</span>
                  <code>{state.uploaded.document?.id ?? parsed.id}</code>
                </div>
                <div>
                  <span>Ingestion job</span>
                  <code>{state.uploaded.job.id}</code>
                </div>
              </div>

              {warnings.length > 0 && (
                <div className="warning-box">
                  <strong>Warnings</strong>
                  {warnings.map((warning) => (
                    <p key={warning}>{warning}</p>
                  ))}
                </div>
              )}

              {parsed.tables.length > 0 && (
                <div className="preview-section">
                  <h3>Tables</h3>
                  {parsed.tables.map((table) => (
                    <div className="table-preview" key={table.element_id}>
                      <strong>{table.name ?? "Table"}</strong>
                      <div className="table-scroll">
                        <table>
                          <thead>
                            <tr>
                              {table.headers.map((header, index) => (
                                <th key={`${header}-${index}`}>{header}</th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {table.rows.slice(0, 5).map((row, rowIndex) => (
                              <tr key={rowIndex}>
                                {row.map((cell, cellIndex) => (
                                  <td key={cellIndex}>{String(cell ?? "")}</td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {parsed.links.length > 0 && (
                <div className="preview-section">
                  <h3>Document links ({parsed.links.length})</h3>
                  <ul className="link-list">
                    {parsed.links.map((link) => {
                      let safeToOpen = false;
                      try {
                        safeToOpen = ["https:", "http:", "mailto:", "tel:"].includes(
                          new URL(link.url).protocol,
                        );
                      } catch {
                        safeToOpen = false;
                      }
                      return (
                        <li key={link.element_id}>
                          <span>{link.text || link.url}</span>
                          {safeToOpen ? (
                            <a href={link.url} target="_blank" rel="noopener noreferrer">
                              {link.url}
                            </a>
                          ) : (
                            <code>{link.url}</code>
                          )}
                          {link.page_number ? <small>Page {link.page_number}</small> : null}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}

              <div className="preview-section">
                <h3>Extracted text preview</h3>
                <pre>{parsed.text || "No text was extracted."}</pre>
              </div>

              <button
                className="another-file"
                type="button"
                onClick={() => inputRef.current?.click()}
              >
                Upload another file
              </button>
            </section>
          )}

          <div
            className={`composer ${dragging ? "dragging" : ""} ${
              state.type === "success" ? "with-result" : ""
            }`}
            onDragEnter={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragOver={(event) => event.preventDefault()}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
          >
            <input
              ref={inputRef}
              className="file-input"
              type="file"
              accept={acceptedExtensions.join(",")}
              onChange={handleInput}
              disabled={state.type === "loading"}
            />
            <div className="composer-actions">
              <button
                className="attach-button"
                type="button"
                aria-label="Upload document"
                onClick={() => inputRef.current?.click()}
                disabled={state.type === "loading"}
              >
                +
              </button>
              <button
                className="upload-button"
                type="button"
                onClick={() => inputRef.current?.click()}
                disabled={state.type === "loading"}
              >
                Upload files
              </button>
            </div>
            <p>PDF, DOCX, XLSX, PPTX, HTML, TXT, Markdown, or images</p>
          </div>
        </div>
      </section>

      {state.type === "loading" && (
        <div className="loading-overlay" role="status" aria-live="polite">
          <div className="loading-card">
            <div className="spinner" />
            <strong>Parsing {state.filename}</strong>
            <p>Running ingestion and document extraction…</p>
          </div>
        </div>
      )}
    </main>
  );
}
