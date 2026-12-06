import { useEffect, useId, useRef, useState } from "react";
import type { QueryResult, Source } from "../api";

/** An answer that is still streaming in. */
export interface PendingAnswer {
  question: string;
  answer: string;
  sources: Source[];
}

interface Props {
  /** Title of the open chat; null for a new chat that has no questions yet */
  title: string | null;
  results: QueryResult[];
  hasOlder: boolean;
  loadingOlder: boolean;
  pending: PendingAnswer | null;
  /** An answer is being generated (possibly in another chat): no new question until it's done */
  busy?: boolean;
  canAsk: boolean;
  scope?: string;
  onAddSample?: () => Promise<void>;
  sampleLoading?: boolean;
  documentProcessing?: boolean;
  sampleQuestions?: readonly string[];
  onShowDocuments?: () => void;
  onUploadDocuments?: () => void;
  onAsk: (question: string) => Promise<boolean | void>;
  onLoadOlder: () => Promise<void>;
  onDeleteQuestion: (result: QueryResult) => Promise<void>;
}

const LLM_LABELS: Record<string, string> = {
  retrieval_only: "From document evidence",
  similarity_cutoff: "No close passage found",
  insufficient_evidence: "Insufficient evidence",
  unverified_generation: "Answer could not be verified",
  partial_project_list: "Partial project list",
  "all LLMs failed": "Answer model unavailable",
};

export function llmLabel(llm: string): string {
  return LLM_LABELS[llm] ?? llm;
}

export function ChatPanel({
  title,
  results,
  hasOlder,
  loadingOlder,
  pending,
  busy = pending !== null,
  canAsk,
  scope,
  onAddSample,
  sampleLoading,
  documentProcessing,
  sampleQuestions,
  onShowDocuments,
  onUploadDocuments,
  onAsk,
  onLoadOlder,
  onDeleteQuestion,
}: Props) {
  const [question, setQuestion] = useState("");
  const [suggestionIndex, setSuggestionIndex] = useState(0);
  const endRef = useRef<HTMLDivElement>(null);
  const showSuggestion = canAsk && !busy && !question && Boolean(sampleQuestions?.length);
  const suggestion = showSuggestion ? sampleQuestions?.[suggestionIndex] : undefined;

  useEffect(() => {
    if (!showSuggestion || !sampleQuestions?.length) return;
    const count = sampleQuestions.length;
    setSuggestionIndex(Math.floor(Math.random() * count));
    if (count < 2) return;
    const timer = window.setInterval(() => {
      const offset = 1 + Math.floor(Math.random() * (count - 1));
      setSuggestionIndex((index) => (index + offset) % count);
    }, 9000);
    return () => window.clearInterval(timer);
  }, [showSuggestion, sampleQuestions]);

  // Follow new answers (not older history being loaded above)
  const lastId = results.at(-1)?.id;
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [lastId, pending?.question, pending?.answer.length]);

  async function submit(e: { preventDefault(): void }) {
    e.preventDefault();
    const q = question.trim() || suggestion;
    if (!q || busy || !canAsk) return;
    setQuestion("");
    if (await onAsk(q) === false) setQuestion((draft) => draft || q);
  }

  return (
    <section className="panel chat">
      <div className="chat-toolbar">
        <h2 className="chat-heading" title={title ?? undefined}>
          {title ?? "New chat"}
        </h2>
        {scope && <span className="chat-scope" title="Documents available for this question">{scope}</span>}
      </div>

      <div className="thread">
        {hasOlder && (
          <button className="text-button load-older" disabled={loadingOlder} onClick={() => void onLoadOlder()}>
            {loadingOlder ? "Loading…" : "Load earlier questions"}
          </button>
        )}
        {results.length === 0 && !pending && (
          <div className="welcome">
            <h3>Ask about your documents</h3>
            <p className="muted">
              {canAsk
                ? "Ask a question and open the sources to see the passages behind the answer."
                : "Upload a document to start asking questions and check the answers against the original."}
            </p>
            <div className="welcome-actions">
              {documentProcessing && !canAsk && <span className="muted small" role="status">Preparing your document…</span>}
              {onAddSample && (
                <button type="button" className="primary" disabled={sampleLoading} onClick={() => void onAddSample()}>
                  {sampleLoading ? "Adding test PDF…" : "Try the test PDF"}
                </button>
              )}
              {!canAsk && onShowDocuments && (
                <button type="button" className="text-button mobile-upload" onClick={onShowDocuments}>Go to documents</button>
              )}
              {!canAsk && onUploadDocuments && (
                <button type="button" className="text-button desktop-upload" onClick={onUploadDocuments}>Upload a file <span aria-hidden="true">↑</span></button>
              )}
            </div>
          </div>
        )}
        {results.map((r) => (
          <Exchange key={r.id} result={r} onDelete={() => void onDeleteQuestion(r)} />
        ))}
        {pending && (
          <div className="exchange" aria-live="polite" aria-busy="true">
            <div className="question">{pending.question}</div>
            <div className="answer">
              {pending.answer ? (
                <p className="answer-text streaming">{pending.answer}</p>
              ) : (
                <p className="muted">
                  {pending.sources.length ? "Generating an answer…" : "Searching documents…"}
                </p>
              )}
              {pending.sources.length > 0 && <Sources sources={pending.sources} />}
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <form className="ask" onSubmit={submit}>
        <div className="ask-input">
          <textarea
            value={question}
            className={suggestion ? "has-suggestion" : undefined}
            aria-label="Question"
            placeholder={suggestion ?? (canAsk ? "Ask a question about your documents…" : "Upload a document to start asking questions")}
            disabled={!canAsk}
            rows={2}
            maxLength={2000}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) void submit(e);
            }}
          />
          {suggestion && <span key={suggestion} className="ask-suggestion" aria-hidden="true">{suggestion}</span>}
        </div>
        <button type="submit" disabled={!canAsk || (!question.trim() && !suggestion) || busy}>
          Ask <span className="send-mark" aria-hidden="true" />
        </button>
      </form>
    </section>
  );
}

function Sources({ sources, id }: { sources: Source[]; id?: string }) {
  return (
    <details id={id} className="sources">
      <summary>
        {sources.length} source{sources.length > 1 ? "s" : ""}
      </summary>
      <ol>
        {sources.map((s) => (
          <li key={s.source_id} id={id ? `${id}-${s.source_id}` : undefined} tabIndex={id ? -1 : undefined}>
            <div className="source-meta">
              <strong>{s.filename}</strong>
              {s.page !== null && <span> · page {s.page}</span>}
              <span className="muted" title={s.section_match ? undefined : "Similarity measures the passage’s match to the question. The passage itself is the evidence."}>
                {s.section_match ? " · Projects section" : ` · similarity ${s.similarity.toFixed(3)}`}
              </span>
            </div>
            <blockquote>{s.content}</blockquote>
          </li>
        ))}
      </ol>
    </details>
  );
}

function Exchange({ result, onDelete }: { result: QueryResult; onDelete: () => void }) {
  const sourcesId = useId();
  const available = new Set(result.sources.map((source) => source.source_id));
  const answer = result.answer.split(/(\[Source \d+\])/g).map((text, index) => {
    const number = Number(/^\[Source (\d+)\]$/.exec(text)?.[1]);
    if (!available.has(number)) return text;
    const target = `${sourcesId}-${number}`;
    return (
      <button key={index} type="button" className="citation" aria-label={`View source ${number}`} aria-controls={target}
        onClick={() => {
          const details = document.getElementById(sourcesId) as HTMLDetailsElement | null;
          if (details) details.open = true;
          document.getElementById(target)?.focus();
        }}>
        {text}
      </button>
    );
  });

  return (
    <div className="exchange">
      <div className="question-row">
        <button
          className="icon-button delete-question"
          title="Delete this question"
          aria-label={`Delete question: ${result.question}`}
          onClick={onDelete}
        >
          ×
        </button>
        <div className="question">{result.question}</div>
      </div>
      <div className="answer">
        <p className="answer-text">{answer}</p>
        <span className="tag">{llmLabel(result.llm)}</span>
        {result.sources.length > 0 && <Sources id={sourcesId} sources={result.sources} />}
      </div>
    </div>
  );
}
