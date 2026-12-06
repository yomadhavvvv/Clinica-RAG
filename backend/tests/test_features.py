"""Streaming answers, the similarity cutoff, history pagination/deletion and OCR."""

import io
import json
import re

import pytest

from app.config import get_settings
from app.deps import embedder_dep, llm_dep
from app.main import app
from app.rag.loaders import ocr_available
from tests.test_api import ASTHMA_TEXT, CFS_TEXT, StubChatModel, chain, upload


def stream(client, question, **body):
    """POST /api/query/stream and return the parsed (event, data) pairs."""
    with client.stream("POST", "/api/query/stream", json={"question": question, **body}) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        raw = "".join(resp.iter_text())
    events = []
    for block in raw.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def use_llm(llm):
    app.dependency_overrides[llm_dep] = lambda: llm


def test_skills_list_reads_the_whole_scoped_section(client, fake_llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "chunk_size", 120)
    monkeypatch.setattr(get_settings(), "chunk_overlap", 25)
    document = upload(client, "profile.txt", (
        "Technical Skills\n"
        "Languages: Rust, Python, and Kotlin\n"
        "Data engineering: PostgreSQL, dbt, and data modeling\n"
        "Testing: Playwright, pytest, and integration testing\n"
        "Experience\n"
        "Developed communication skills while leading a volunteer team."
    )).json()["id"]
    upload(client, "other.txt", "Skills\nCOBOL and tax preparation")
    result = stream(client, "What are the skills?", document_ids=[document], top_k=1)[-1][1]
    for text in ("Rust", "PostgreSQL", "Playwright"):
        assert text in result["answer"]
        assert any(text in source["content"] for source in result["sources"])
    assert "communication" not in result["answer"]
    assert "COBOL" not in result["answer"]
    assert all(source["document_id"] == document for source in result["sources"])
    assert fake_llm.prompts == []


# --- streaming


def test_stream_sends_sources_tokens_then_saved_answer(client):
    upload(client, "cfs.txt", CFS_TEXT)
    events = stream(client, "What are the core symptoms?")
    kinds = [e for e, _ in events]
    assert kinds[0] == "sources" and kinds[-1] == "done"
    assert kinds == ["sources", "token", "done"]

    sources = events[0][1]["sources"]
    assert sources and sources[0]["filename"] == "cfs.txt"
    done = events[-1][1]
    assert done["answer"] == "Fake answer [Source 1]." == "".join(d["text"] for e, d in events if e == "token").strip()
    assert done["llm"] == "fake:echo"
    assert done["sources"] == sources
    # The streamed answer is saved like a normal one
    assert client.get("/api/queries").json()[0]["id"] == done["id"]


def test_stream_falls_back_before_first_token(client):
    use_llm(chain(StubChatModel(error=RuntimeError("429 quota")), StubChatModel(reply="From Groq [Source 1].")))
    upload(client, "cfs.txt", CFS_TEXT)
    done = stream(client, "core symptoms")[-1][1]
    assert done["answer"] == "From Groq [Source 1]."
    assert done["llm"] == "stub1"


def test_stream_interrupted_mid_answer_shows_only_the_excerpts(client):
    first = StubChatModel(reply="Pacing is the main", fail_after=2)
    second = StubChatModel(reply="should not be used")
    use_llm(chain(first, second))
    upload(client, "cfs.txt", CFS_TEXT)
    done = stream(client, "What treatment uses pacing?")[-1][1]
    assert done["answer"].startswith("The generated answer was interrupted.")
    assert "Pacing is" not in done["answer"]
    assert "interrupted" in done["answer"]
    assert done["llm"] == "stub0 (interrupted)"
    assert second.calls == 0  # no restart on another model once text has been shown


@pytest.mark.parametrize("reply", [
    "The fee is $99 [Source 1].",
    "The fee is $15 [Source 2].",
    "The fee is $15.",
])
def test_unverified_generated_text_is_not_displayed_or_saved(client, reply):
    use_llm(chain(StubChatModel(reply=reply)))
    upload(client, "reservations.txt", "The late fee is $15 for a standard reservation.")
    question = "What is the fee for a standard reservation?"
    response = client.post("/api/query", json={"question": question}).json()
    events = stream(client, question)
    done = events[-1][1]
    assert response["answer"] == done["answer"]
    assert response["llm"] == done["llm"] == "unverified_generation"
    assert "$15" in done["answer"] and "could not be verified" in done["answer"]
    assert reply not in "".join(data["text"] for event, data in events if event == "token")


def test_generated_identifier_must_appear_in_its_cited_passage():
    from app.rag.grounding import checked_answer

    evidence = ["The spare fuses for LQ-704 are in Bin F7."]
    assert checked_answer("Check Bin F8 [Source 1].", evidence, "Unknown.") is None
    assert checked_answer("Check Bin F7 for LQ‑704 【Source 1】.", evidence, "Unknown.") is not None


def test_generated_claims_use_their_own_citations():
    from app.rag.grounding import checked_answer

    evidence = ["The standard fee is $15.", "The premium fee is $60."]
    swapped = "The standard fee is $60 [Source 1]. The premium fee is $15 [Source 2]."
    correct = "The standard fee is $15 [Source 1]. The premium fee is $60 [Source 2]."
    assert checked_answer(swapped, evidence, "Unknown.") is None
    assert checked_answer(correct, evidence, "Unknown.") == correct


def test_generated_number_accepts_thousands_separators_without_changing_value():
    from app.rag.grounding import checked_answer

    evidence = ["The capacity is 1,500 liters."]
    correct = "The capacity is 1500 liters [Source 1]."
    assert checked_answer(correct, evidence, "Unknown.") == correct
    assert checked_answer("The capacity is 150 liters [Source 1].", evidence, "Unknown.") is None


def test_ingestion_rejects_an_incomplete_embedding_batch(client):
    class IncompleteEmbedder:
        def embed(self, texts):
            return []

    app.dependency_overrides[embedder_dep] = IncompleteEmbedder
    result = upload(client, "check.txt", "A document with enough text to produce a chunk.")
    assert result.status_code == 202
    doc = client.get("/api/documents").json()[0]
    assert doc["status"] == "failed"
    assert client.get("/api/info").json()["chunks"] == 0


def test_valid_alternate_citation_and_numeric_evidence_are_kept(client):
    use_llm(chain(StubChatModel(reply="The fee is $15【Source 1】.")))
    upload(client, "reservations.txt", "The late fee is 15 dollars for a standard reservation.")
    done = stream(client, "What is the fee for a standard reservation?")[-1][1]
    assert done["answer"] == "The fee is $15[Source 1]."
    assert done["llm"] == "stub0"


def test_weak_semantic_score_can_return_direct_evidence_with_a_configured_model(client, fake_llm, monkeypatch):
    upload(client, "service.txt", "Backup retention lasts 28 days.")
    monkeypatch.setattr(get_settings(), "min_similarity", 0.99)
    done = stream(client, "How long do you retain backups?")[-1][1]
    assert "28 days" in done["answer"]
    assert done["llm"] == "retrieval_only"
    assert fake_llm.prompts == []


def test_stream_when_all_providers_fail(client):
    use_llm(chain(StubChatModel(error=RuntimeError("down"))))
    upload(client, "cfs.txt", CFS_TEXT)
    done = stream(client, "What treatment uses pacing?")[-1][1]
    assert done["llm"] == "all LLMs failed"
    assert "pacing" in done["answer"]


@pytest.mark.no_llm
def test_stream_without_llm(client):
    upload(client, "cfs.txt", CFS_TEXT)
    events = stream(client, "What treatment uses pacing?")
    assert events[-1][1]["llm"] == "retrieval_only"
    assert "pacing" in events[-1][1]["answer"]


def test_stream_validation_errors_are_plain_http(client):
    assert client.post("/api/query/stream", json={"question": ""}).status_code == 422


# --- similarity cutoff


def test_similarity_cutoff_refuses_without_calling_llm(client, fake_llm, monkeypatch):
    upload(client, "cfs.txt", CFS_TEXT)
    monkeypatch.setattr(get_settings(), "min_similarity", 0.99)
    for body in (
        client.post("/api/query", json={"question": "Who won the 2018 World Cup?"}).json(),
        stream(client, "Who won the 2018 World Cup?")[-1][1],
    ):
        assert body["llm"] == "similarity_cutoff"
        assert "cannot answer" in body["answer"]
        assert body["sources"]  # the closest passages are still shown
    assert fake_llm.prompts == []


def test_similarity_cutoff_lets_relevant_questions_through(client, fake_llm, monkeypatch):
    upload(client, "cfs.txt", CFS_TEXT)
    monkeypatch.setattr(get_settings(), "min_similarity", 0.05)
    body = client.post("/api/query", json={"question": "post-exertional malaise unrefreshing sleep"}).json()
    assert body["llm"] == "fake:echo"
    assert len(fake_llm.prompts) == 1


def test_process_answers_follow_numbered_steps_across_chunks(client, fake_llm, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "min_similarity", 0.99)
    monkeypatch.setattr(settings, "chunk_size", 180)
    monkeypatch.setattr(settings, "chunk_overlap", 48)
    steps = [
        "Log the return request with the service desk.",
        "Match the serial number to the checkout record.",
        "Inspect the device for damage and record its condition.",
        "Return the device to the assigned storage cabinet.",
        "Email the borrower a receipt.",
    ]
    manual = "\n".join([
        "How equipment return works",
        "Follow these steps:",
        *(f"{i}. {step}" for i, step in enumerate(steps, 1)),
        "Repair escalation",
        "1. Call the repair vendor.",
        "2. Flag the damaged item.",
    ])
    manual_id = upload(client, "manual.txt", manual).json()["id"]
    other_id = upload(client, "other.txt", "The equipment return process was discussed at a meeting.").json()["id"]

    for question in (
        "What is the equipment return process?",
        "What are the stages of the equipment return procedure?",
        "How does the equipment return process work?",
    ):
        result = stream(client, question, document_ids=[manual_id], top_k=1)[-1][1]
        lines = result["answer"].splitlines()[1:]
        assert len(lines) == len(steps)
        assert len(result["sources"]) >= 2
        for index, (line, step) in enumerate(zip(lines, steps), 1):
            assert line.startswith(f"{index}. {step} ")
            citations = [int(n) for n in re.findall(r"\[Source (\d+)\]", line)]
            assert citations
            assert any(step in result["sources"][n - 1]["content"] for n in citations)
        assert result["llm"] == "retrieval_only"

    absent = stream(client, "What is the equipment repair process?", document_ids=[manual_id])[-1][1]
    assert "cannot answer" in absent["answer"]
    excluded = stream(client, "What is the equipment return process?", document_ids=[other_id])[-1][1]
    assert all(step not in excluded["answer"] for step in steps)
    assert fake_llm.prompts == []


# --- history pagination and deletion


def test_history_pagination(client):
    upload(client, "cfs.txt", CFS_TEXT)
    for i in range(5):
        client.post("/api/query", json={"question": f"question {i}"})

    first = client.get("/api/queries", params={"limit": 2})
    assert first.headers["x-total-count"] == "5"
    assert [q["question"] for q in first.json()] == ["question 4", "question 3"]
    rest = client.get("/api/queries", params={"limit": 2, "offset": 4}).json()
    assert [q["question"] for q in rest] == ["question 0"]
    assert client.get("/api/queries", params={"limit": 0}).status_code == 422


def test_delete_one_question_and_clear_history(client):
    upload(client, "cfs.txt", CFS_TEXT)
    ids = [client.post("/api/query", json={"question": f"q{i}"}).json()["id"] for i in range(3)]

    assert client.delete(f"/api/queries/{ids[1]}").status_code == 204
    assert client.delete(f"/api/queries/{ids[1]}").status_code == 404
    assert [q["id"] for q in client.get("/api/queries").json()] == [ids[2], ids[0]]

    assert client.delete("/api/queries").status_code == 204
    resp = client.get("/api/queries")
    assert resp.json() == [] and resp.headers["x-total-count"] == "0"
    # Clearing history leaves documents alone
    assert len(client.get("/api/documents").json()) == 1


def test_document_list_pagination(client):
    for name in ("a.txt", "b.txt", "c.txt"):
        upload(client, name, ASTHMA_TEXT)
    resp = client.get("/api/documents", params={"limit": 2, "offset": 1})
    assert resp.headers["x-total-count"] == "3"
    assert [d["filename"] for d in resp.json()] == ["b.txt", "a.txt"]


# --- OCR


def scanned_pdf(text: str) -> bytes:
    """A PDF whose only page is an image of `text` (no text layer), like a scanner produces."""
    import pymupdf

    with pymupdf.open() as source:
        page = source.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 750), text, fontsize=14)
        image = page.get_pixmap(dpi=200).tobytes("png")
    with pymupdf.open() as scanned:
        scanned.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), stream=image)
        return scanned.tobytes()


SCANNED_TEXT = "Warfarin requires regular INR monitoring.\nThe usual target INR range is 2.0 to 3.0."


@pytest.mark.skipif(not ocr_available(), reason="tesseract is not installed")
def test_scanned_pdf_is_read_with_ocr(client):
    resp = client.post("/api/documents", files={"file": ("scan.pdf", io.BytesIO(scanned_pdf(SCANNED_TEXT)), "application/pdf")})
    doc = client.get(f"/api/documents/{resp.json()['id']}").json()
    assert doc["status"] == "ready", doc
    assert doc["ocr_pages"] == 1

    body = client.post("/api/query", json={"question": "What is the target INR range for warfarin?"}).json()
    assert "2.0 to 3.0" in body["sources"][0]["content"]


def test_scanned_pdf_without_ocr_fails_clearly(client, monkeypatch):
    pytest.importorskip("pymupdf")
    monkeypatch.setattr(get_settings(), "ocr_enabled", False)
    resp = client.post("/api/documents", files={"file": ("scan.pdf", io.BytesIO(scanned_pdf(SCANNED_TEXT)), "application/pdf")})
    doc = client.get(f"/api/documents/{resp.json()['id']}").json()
    assert doc["status"] == "failed"
    assert "No extractable text" in doc["error"]
    assert doc["ocr_pages"] == 0


def test_text_pdf_does_not_use_ocr(client):
    pymupdf = pytest.importorskip("pymupdf")
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Metformin is first-line therapy for type 2 diabetes.")
        data = pdf.tobytes()
    resp = client.post("/api/documents", files={"file": ("text.pdf", io.BytesIO(data), "application/pdf")})
    doc = client.get(f"/api/documents/{resp.json()['id']}").json()
    assert doc["status"] == "ready" and doc["ocr_pages"] == 0


# --- search


def test_search_returns_passages_without_llm_or_history(client, fake_llm):
    upload(client, "cfs.txt", CFS_TEXT)
    upload(client, "asthma.txt", ASTHMA_TEXT)
    hits = client.post("/api/search", json={"question": "inhaled corticosteroids asthma", "top_k": 1}).json()
    assert len(hits) == 1 and hits[0]["filename"] == "asthma.txt"
    assert fake_llm.prompts == []
    assert client.get("/api/queries").json() == []
