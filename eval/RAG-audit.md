# ClinicaRAG reliability audit

## Data flow

The uploaded ZIP establishes the original React → FastAPI → page extraction and overlapping character chunks → MiniLM → PostgreSQL/pgvector → question embedding and cosine retrieval → prompt → answer pipeline. The current deployment branch also runs local ONNX embeddings, adds hybrid full-text ranking, and checks generated answers before streaming the result. Authentication scopes documents and chats to the signed-in user. The database retains chunk text, page numbers, embeddings and chat history. The frontend renders the stored citations and exposes document selection and processing status.

The candidate retains that architecture. Ingestion now checks that every input passage has a corresponding vector before committing. The answer path checks separately cited statements against their respective sources. The evaluator can independently call the search API and compare the ranked passages with expected facts before inspecting the final answer.

## Confirmed defects

- The validator pooled numbers and identifiers across all citations in a paragraph. Swapping two prices and their citations passed the old validator. The new check rejects that case and keeps the correctly cited version.
- The validator rejected an equivalent thousands-formatted quantity. It now normalizes well-formed comma grouping before checking the value.
- Ingestion paired chunks and embeddings with a truncating zip. A short batch could mark a document ready with missing passages. A strict pairing check rolls back the insert and records a failed document.
- Hosted demo rate limiting interrupted a traced evaluation and its cleanup. The evaluator honors numeric Retry-After headers for API calls made after sign-in, including the temporary account deletion. The scored trace ran in the isolated local service with demo request limits disabled.

## Verification

| Test | Baseline | Candidate |
| --- | --- | --- |
| Existing streaming QA suite, local MiniLM and pgvector | 28/28 | 28/28 |
| Swapped-citation reproduction | Incorrect answer accepted | Rejected |
| Equivalent thousands separator | Correct answer rejected | Accepted |
| Backend suite | 93 tests in preceding verification | 96 passed in this audit |

The candidate traced run hit at least one expected fact and found all expected facts for 20/20 answerable queries in its top four results, with MRR@4 of 1.000 under the evaluator's lexical relevance rules. The suite uses five fictional files, including an OCR scan. The first baseline run did not collect independent retrieval traces. This comparison establishes regression coverage and catches specific generation validation defects. It provides no evidence of improved general retrieval accuracy.

## Remaining limits and deployment

The PDF extractor still flattens layout into text. Table association, multi-column reading order, and partially scanned pages need labeled evaluation before changing ingestion. Chunking is page-local. Fixed cosine gates, entity filters, and ranked evidence windows can still miss paraphrases and cross-page answers. Citation and numeric checks do not establish semantic entailment. Larger PDFs, mixed languages, concurrency, hosted memory and live provider behavior remain unverified in this audit.

The candidate includes no database migration, embedding model change, or index rebuild. Review the candidate branch and run the local trace before merging into the existing deployment branch. In Render, deploy the reviewed commit on the existing service with the existing database connection. Do not change the Neon database or add billing settings. Existing answers remain in chat history; rerun a question for the updated checks to apply.
