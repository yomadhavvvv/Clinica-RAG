import { useId, useRef } from "react";
import "./architecture.css";

export function ArchitectureDialog() {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();

  return (
    <>
      <button
        type="button"
        className="text-button architecture-trigger"
        aria-haspopup="dialog"
        onClick={() => dialog.current?.showModal()}
      >
        Architecture
      </button>

      <dialog ref={dialog} className="architecture-dialog" aria-labelledby={heading}>
        <div className="architecture-heading">
          <div>
            <h2 id={heading}>How ClinicaRAG works</h2>
            <p className="muted">From uploading a file to checking the passage behind an answer.</p>
          </div>
          <form method="dialog">
            <button autoFocus className="text-button architecture-close" type="submit">Close</button>
          </form>
        </div>

        <div className="architecture-body">
          <section className="architecture-lane" aria-label="Document indexing">
            <h3>When you upload</h3>
            <ol className="architecture-flow">
              <li>
                <span>Upload a file</span>
                <p>The browser sends PDFs, DOCX, and TXT files to FastAPI.</p>
              </li>
              <li>
                <span>Extract the text</span>
                <p>Read each PDF page. Tesseract OCR reads scanned pages with no usable text layer.</p>
              </li>
              <li>
                <span>Chunk and embed</span>
                <p>Split the text into overlapping passages and embed them locally with MiniLM.</p>
              </li>
            </ol>
          </section>

          <div className="architecture-index">
            <span className="architecture-index-in" aria-hidden="true" />
            <span className="architecture-index-out" aria-hidden="true" />
            <strong>PostgreSQL + pgvector</strong>
            <p>Stores each passage with its vector, filename, and page where available. This index feeds the search below.</p>
          </div>

          <section className="architecture-lane" aria-label="Question answering">
            <h3>When you ask</h3>
            <ol className="architecture-flow">
              <li>
                <span>Ask a question</span>
                <p>Search all your ready documents or only the files you select.</p>
              </li>
              <li>
                <span>Search for evidence</span>
                <p>Rank passages using both vector similarity and PostgreSQL full-text search.</p>
              </li>
              <li>
                <span>Return an answer</span>
                <p>Stream a cited answer or source excerpts. If evidence is too weak, show a refusal.</p>
              </li>
            </ol>
          </section>

          <dl className="architecture-details">
            <div>
              <dt>Answer checks</dt>
              <dd>When a model is configured, ClinicaRAG checks its citations, numbers, and identifiers before displaying its answer.</dd>
            </div>
            <div>
              <dt>Public deployment</dt>
              <dd>Render runs the Docker service with React and FastAPI. Neon hosts PostgreSQL and pgvector.</dd>
            </div>
          </dl>
        </div>
      </dialog>
    </>
  );
}
