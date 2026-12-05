import io

import pytest

CFS_TEXT = """Chronic Fatigue Syndrome (CFS), also known as Myalgic Encephalomyelitis, is a complex long-term illness.

Diagnosis requires all three core symptoms: a substantial reduction in activity lasting more than six months,
post-exertional malaise, and unrefreshing sleep.

Treatment focuses on symptom management, including pacing, medications for sleep and pain,
and cognitive behavioral therapy.
"""

ASTHMA_TEXT = """Asthma is a chronic inflammatory disease of the airways.
Inhaled corticosteroids are the mainstay of long-term asthma control.
"""


def upload(client, name, text):
    return client.post("/api/documents", files={"file": (name, io.BytesIO(text.encode()), "text/plain")})


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_upload_processes_document(client):
    resp = upload(client, "cfs.txt", CFS_TEXT)
    assert resp.status_code == 202
    doc_id = resp.json()["id"]

    # TestClient runs background tasks before returning, so ingestion is done
    doc = client.get(f"/api/documents/{doc_id}").json()
    assert doc["status"] == "ready", doc
    assert doc["filename"] == "cfs.txt"
    assert doc["num_chunks"] >= 1

    assert [d["id"] for d in client.get("/api/documents").json()] == [doc_id]


def test_upload_rejects_unsupported_and_empty(client):
    resp = client.post("/api/documents", files={"file": ("notes.doc", io.BytesIO(b"x"), "application/msword")})
    assert resp.status_code == 415
    resp = client.post("/api/documents", files={"file": ("empty.txt", io.BytesIO(b""), "text/plain")})
    assert resp.status_code == 400
    assert client.get("/api/documents").json() == []


def test_upload_rejects_large_file(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    resp = upload(client, "big.txt", "a" * (1024 * 1024 + 1))
    assert resp.status_code == 413


def test_unreadable_document_is_marked_failed(client):
    resp = client.post("/api/documents", files={"file": ("bad.pdf", io.BytesIO(b"not a pdf"), "application/pdf")})
    assert resp.status_code == 202
    doc = client.get(f"/api/documents/{resp.json()['id']}").json()
    assert doc["status"] == "failed"
    assert doc["error"]


def test_query_uses_llm_with_retrieved_context(client, fake_llm):
    upload(client, "cfs.txt", CFS_TEXT)
    resp = client.post("/api/query", json={"question": "What are the core symptoms for diagnosis?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["answer"] == "Fake answer [Source 1]."
    assert body["llm"] == "fake:echo"
    assert body["sources"] and body["sources"][0]["filename"] == "cfs.txt"
    assert "post-exertional malaise" in fake_llm.prompts[0]
    assert -1.0 <= body["sources"][0]["similarity"] <= 1.0


def test_query_ranks_relevant_document_first(client):
    upload(client, "cfs.txt", CFS_TEXT)
    upload(client, "asthma.txt", ASTHMA_TEXT)
    body = client.post("/api/query", json={"question": "inhaled corticosteroids asthma control"}).json()
    assert body["sources"][0]["filename"] == "asthma.txt"


def test_query_filters_by_document(client):
    cfs_id = upload(client, "cfs.txt", CFS_TEXT).json()["id"]
    upload(client, "asthma.txt", ASTHMA_TEXT)
    body = client.post(
        "/api/query", json={"question": "asthma corticosteroids", "document_ids": [cfs_id], "top_k": 10}
    ).json()
    assert body["sources"]
    assert {s["document_id"] for s in body["sources"]} == {cfs_id}


@pytest.mark.no_llm
def test_query_without_llm_returns_excerpts(client):
    upload(client, "cfs.txt", CFS_TEXT)
    body = client.post("/api/query", json={"question": "What treatment uses pacing?"}).json()
    assert body["llm"] == "retrieval_only"
    assert "pacing" in body["answer"]


@pytest.mark.no_llm
def test_excerpts_preserve_wrapped_sentences_and_cite_the_matching_source(client):
    text = (
        "The intake checklist requires a badge check,\n"
        "a signature, and approval from a supervisor.\n"
        "The old checklist used a paper stamp."
    )
    upload(client, "checklist.txt", text)
    body = client.post("/api/query", json={"question": "What does the intake checklist require?"}).json()
    expected = (
        "The intake checklist requires a badge check, "
        "a signature, and approval from a supervisor."
    )
    assert f"[Source 1] {expected}" in body["answer"]
    assert body["sources"][0]["filename"] == "checklist.txt"
    assert expected in " ".join(body["sources"][0]["content"].split())


@pytest.mark.no_llm
def test_excerpts_keep_single_digit_terms_that_distinguish_questions(client):
    text = (
        "The status report groups requests by urgency. "
        "Tier 2 requests take three working days. "
        "Tier 1 requests take one working day."
    )
    upload(client, "tiers.txt", text)
    body = client.post("/api/query", json={"question": "How long do tier 1 requests take?"}).json()
    assert body["answer"].split("\n\n")[1] == "[Source 1] Tier 1 requests take one working day."


@pytest.mark.no_llm
def test_low_similarity_excerpt_requires_direct_evidence(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "min_similarity", 0.99)
    upload(client, "handover.txt", "The evening handover uses a green folder. It starts at 16:45.")
    evening = client.post("/api/query", json={"question": "When does the evening handover start?"}).json()
    afternoon = client.post("/api/query", json={"question": "When does the afternoon handover start?"}).json()
    assert evening["llm"] == "retrieval_only"
    assert "[Source 1]" in evening["answer"] and "16:45" in evening["answer"]
    assert afternoon["llm"] == "similarity_cutoff"
    assert "cannot answer" in afternoon["answer"]


@pytest.mark.no_llm
def test_excerpts_keep_the_following_sentence_when_it_supplies_the_detail(client):
    upload(
        client, "handover.txt",
        "Juniper Clinic uses a blue folder for the morning handover. "
        "The folder is kept in Cabinet 4."
    )
    result = client.post("/api/query", json={"question": "Where is the blue morning handover folder stored?"}).json()
    assert result["answer"].count("[Source 1]") == 1
    assert "The folder is kept in Cabinet 4." in result["answer"]


def test_project_inventory_reads_full_section_and_respects_scope(client, other_client, fake_llm, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "min_similarity", 0.99)
    scoped = upload(client, "portfolio.txt", (
        "Projects\n"
        "Campus Navigation Tool — GitHub January 2026\n"
        "- Tech Stack: Python\n"
        + ("- Built an offline map for new students and wrote documentation for volunteers.\n" * 12)
        + "Event Scheduling Console\n"
        "- Tech Stack: JavaScript\n"
        "- Added recurring activities and sign-up lists.\n"
        "Leadership & Extracurricular\n"
        "Outreach Committee — GitHub\n"
    )).json()
    upload(client, "other.txt", "Projects\nTransit Planner — GitHub\n")
    upload(other_client, "private.txt", "Projects\nPrivate Prototype — GitHub\n")

    result = client.post("/api/query", json={
        "question": "what are the name of the project", "document_ids": [scoped["id"]], "top_k": 1,
    }).json()
    assert result["llm"] == "retrieval_only" and fake_llm.prompts == []
    for title in ("Campus Navigation Tool", "Event Scheduling Console"):
        line = next(line for line in result["answer"].splitlines() if title in line)
        source_id = int(line.split("[Source ")[1].split("]")[0])
        source = result["sources"][source_id - 1]
        assert source["document_id"] == scoped["id"] and title in source["content"]
    assert "Outreach Committee" not in result["answer"]
    assert "Transit Planner" not in result["answer"]
    all_documents = client.post("/api/query", json={"question": "list all project titles"}).json()
    assert "Transit Planner" in all_documents["answer"]
    assert "Private Prototype" not in all_documents["answer"]


@pytest.mark.no_llm
def test_project_inventory_reads_titles_followed_by_date_ranges(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "min_similarity", 0.99)
    upload(client, "resume.txt", (
        "PROJECTS\n"
        "Field Notes Planner Jul 2024 - Sep 2024\n"
        "React, FastAPI, PostgreSQL\n"
        "\x7f Built a dashboard for planning weekly trips.\n"
        "Trail Condition Monitor | November 2025 – Present\n"
        "React, TypeScript, PostgreSQL\n"
        "\x7f Added a report for the trail crew.\n"
        "Volunteer Sign-Up Console 03/2026 to 09/2026\n"
        "TypeScript, Redis\n"
        "CERTIFICATIONS\n"
        "Workshop Certificate Jan 2023 - Feb 2023\n"
    ))

    response = client.post("/api/query", json={"question": "what are the name of the project"})
    assert response.status_code == 200
    result = response.json()
    assert result["llm"] == "retrieval_only"
    lines = result["answer"].splitlines()[1:]
    expected = ["Field Notes Planner", "Trail Condition Monitor", "Volunteer Sign-Up Console"]
    assert [line.split(". ", 1)[1].split(" [Source ", 1)[0] for line in lines] == expected
    for title, line in zip(expected, lines):
        source_id = int(line.split("[Source ")[1].split("]")[0])
        assert title in result["sources"][source_id - 1]["content"]


@pytest.mark.no_llm
def test_weak_semantic_match_can_use_a_field_but_rejects_a_related_topic(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "min_similarity", 0.99)
    upload(client, "record.txt", "The CGPA is 8.7. Skills include Microsoft Azure.")
    grade = client.post("/api/query", json={"question": "What is the CGPA listed in the resume?"}).json()
    absent = client.post("/api/query", json={"question": "Which Microsoft Azure certification is listed?"}).json()
    assert grade["llm"] == "retrieval_only" and "8.7" in grade["answer"]
    assert grade["sources"][0]["filename"] == "record.txt"
    assert absent["llm"] == "similarity_cutoff" and "cannot answer" in absent["answer"]


def test_keyword_search_recovers_evidence_outside_the_vector_pool(client, monkeypatch):
    from app.config import get_settings
    from app.deps import embedder_dep
    from app.main import app

    class TestEmbedder:
        def embed(self, texts):
            dimension = get_settings().embedding_dim
            return [
                ([0.93, 0.37] if text.startswith("Ticket ZX42") else [1.0, 0.0]) + [0.0] * (dimension - 2)
                for text in texts
            ]

    monkeypatch.setitem(app.dependency_overrides, embedder_dep, TestEmbedder)
    for index in range(17):
        upload(client, f"unrelated-{index}.txt", "This document describes previous activity.")
    upload(client, "ticket.txt", "Ticket ZX42 has been resolved.")

    response = client.post("/api/search", json={"question": "What is the status of ZX42?", "top_k": 1})
    assert response.status_code == 200
    assert [source["filename"] for source in response.json()] == ["ticket.txt"]


@pytest.mark.no_llm
def test_project_inventory_reads_link_labels_and_ignores_separate_date_rows(client):
    upload(client, "portfolio.txt", (
        "PROJECTS\n"
        "|Garden Planner – Watering Calendar Github\n"
        "Lead Developer\n"
        "Oct 2025 - Nov 2025\n"
        "Created a weekly watering calendar.\n"
        "Technologies / Tools Used : Python, Git, GitHub\n"
        "|Library Search GitHub\n"
        "Individual Project\n"
        "Dec 2025 - Feb 2026\n"
        "Technologies / Tools Used : Python, PostgreSQL\n"
        "Feb 2026\n"
        "Tech Stack: SQL\n"
        "SKILLS\n"
        "Jan 2025 - Mar 2025\n"
    ))
    response = client.post("/api/query", json={"question": "what are the names of the projects?"})
    assert response.status_code == 200
    result = response.json()
    assert result["llm"] == "retrieval_only"
    lines = result["answer"].splitlines()[1:]
    names = [line.split(". ", 1)[1].split(" [Source ", 1)[0] for line in lines]
    assert names == ["Garden Planner – Watering Calendar", "Library Search"]
    for name, line in zip(names, lines):
        source_id = int(line.split("[Source ")[1].split("]")[0])
        assert name in result["sources"][source_id - 1]["content"]


@pytest.mark.no_llm
def test_project_inventory_reads_inline_technology_columns(client):
    upload(client, "engineering.txt", (
        "PROJECTS\n"
        "Rooftop Weather Logger | C, FreeRTOS, ESP32/STM32, I2C, UART\n"
        "• Records wind and rain readings.\n"
        "Museum Ticket Planner | Python, FastAPI, PostgreSQL | GitHub Jul 2024 – Sep 2024\n"
        "• Schedules visits and assigns ticket numbers.\n"
        "EDUCATION\n"
        "Example College | Mathematics, Statistics, Computing\n"
    ))
    response = client.post("/api/query", json={"question": "what are the names of the projects?"})
    assert response.status_code == 200
    result = response.json()
    assert result["answer"].splitlines()[1:] == [
        "1. Rooftop Weather Logger [Source 1]",
        "2. Museum Ticket Planner [Source 1]",
    ]
    assert result["sources"][0]["section_match"] is True
    assert "Rooftop Weather Logger" in result["sources"][0]["content"]


@pytest.mark.no_llm
@pytest.mark.parametrize("include_confirmed", [True, False])
def test_project_list_reports_unverified_entries_and_cites_the_pdf(client, include_confirmed):
    import pymupdf

    text = "PROJECTS\n"
    if include_confirmed:
        text += "Cedar Event Planner | GitHub January 2026\n- Scheduled community events.\n\n"
    text += "Narrow Gauge Archive\n- Catalogued historic railway timetables."
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((40, 60), text)
        data = document.tobytes()
    uploaded = client.post("/api/documents", files={"file": ("portfolio.pdf", data, "application/pdf")})
    assert uploaded.status_code == 202
    result = client.post("/api/query", json={
        "question": "What are the names of the projects?",
        "document_ids": [uploaded.json()["id"]],
    }).json()

    if include_confirmed:
        assert result["llm"] == "partial_project_list"
        assert "Cedar Event Planner" in result["answer"]
        assert "may be incomplete" in result["answer"]
    else:
        assert result["llm"] == "insufficient_evidence"
        assert "could not reliably identify" in result["answer"]
    assert "Narrow Gauge Archive" not in result["answer"]
    assert any(
        source["section_match"] and source["page"] == 1 and "Narrow Gauge Archive" in source["content"]
        for source in result["sources"]
    )


@pytest.mark.parametrize("question", [
    "What is the no. of projects?",
    "How many projects are listed in this resume?",
    "Count the projects",
])
def test_counts_projects_from_sources_before_the_similarity_cutoff(client, fake_llm, monkeypatch, question):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "min_similarity", 0.99)
    upload(client, "portfolio.txt", (
        "PROJECTS\n"
        "Trail Map Viewer GitHub Jul 2024 - Sep 2024\n"
        "Python, Streamlit\n"
        "Volunteer Scheduling Console | GitHub October 2025\n"
        "CERTIFICATIONS\n"
        "GIS Training Jan 2024 - Feb 2024\n"
    ))
    answer = client.post("/api/query", json={"question": question}).json()
    assert answer["answer"].splitlines() == [
        "I identified 2 projects in the Projects section:",
        "1. Trail Map Viewer [Source 1]",
        "2. Volunteer Scheduling Console [Source 1]",
    ]
    assert answer["sources"][0]["section_match"]
    assert fake_llm.prompts == []


@pytest.mark.no_llm
def test_count_reports_a_lower_bound_for_unverified_headings(client):
    upload(client, "portfolio.txt", (
        "PROJECTS\n"
        "Cedar Event Planner | GitHub January 2026\n"
        "- Scheduled community events.\n"
        "Narrow Gauge Archive\n"
        "- Catalogued historic railway timetables."
    ))
    answer = client.post("/api/query", json={"question": "How many projects are there?"}).json()
    assert answer["llm"] == "partial_project_list"
    assert answer["answer"].startswith("I could verify at least 1 project. The total may be higher:")
    assert any("Narrow Gauge Archive" in source["content"] for source in answer["sources"])


def test_query_with_no_documents(client):
    body = client.post("/api/query", json={"question": "anything"}).json()
    assert body["sources"] == []
    assert "cannot answer" in body["answer"]


def test_query_validation(client):
    assert client.post("/api/query", json={"question": ""}).status_code == 422
    assert client.post("/api/query", json={"question": "x", "top_k": 0}).status_code == 422


def test_history_and_delete(client):
    doc_id = upload(client, "cfs.txt", CFS_TEXT).json()["id"]
    client.post("/api/query", json={"question": "first"})
    client.post("/api/query", json={"question": "second"})
    history = client.get("/api/queries").json()
    assert [q["question"] for q in history] == ["second", "first"]

    assert client.delete(f"/api/documents/{doc_id}").status_code == 204
    assert client.get(f"/api/documents/{doc_id}").status_code == 404
    assert client.delete(f"/api/documents/{doc_id}").status_code == 404
    # Chunks are removed with the document
    assert client.get("/api/info").json()["chunks"] == 0


def test_info(client):
    info = client.get("/api/info").json()
    assert info["llm"] == "retrieval_only"
    assert info["documents"] == 0
    assert info["min_similarity"] == 0
    assert isinstance(info["ocr"], bool)


class StubChatModel:
    """Stands in for a LangChain chat model. fail_after=n raises after streaming n pieces."""

    def __init__(self, reply=None, error=None, fail_after=None):
        self.reply, self.error, self.fail_after, self.calls = reply, error, fail_after, 0

    def invoke(self, prompt):
        self.calls += 1
        if self.error:
            raise self.error
        return type("Reply", (), {"content": self.reply})()

    def stream(self, prompt):
        self.calls += 1
        if self.error and self.fail_after is None:
            raise self.error
        for i, word in enumerate((self.reply or "").split(" ")):
            if self.fail_after is not None and i == self.fail_after:
                raise self.error or RuntimeError("connection reset")
            yield type("Chunk", (), {"content": word + " "})()


def chain(*stubs):
    from app.rag.llm import LLM, ChatModel

    return LLM([ChatModel(f"stub{i}", stub) for i, stub in enumerate(stubs)])


def test_llm_chain_uses_first_working_provider():
    first, second = StubChatModel(reply="from first"), StubChatModel(reply="from second")
    assert chain(first, second).generate("q") == ("from first", "stub0")
    assert second.calls == 0


def test_llm_chain_falls_back_on_error_or_empty_reply():
    failing = StubChatModel(error=RuntimeError("quota exceeded"))
    empty = StubChatModel(reply="  ")
    working = StubChatModel(reply="from third")
    assert chain(failing, empty, working).generate("q") == ("from third", "stub2")


def test_llm_chain_raises_when_all_fail():
    from app.rag.llm import AllProvidersFailed

    with pytest.raises(AllProvidersFailed, match="stub0: RuntimeError; stub1: RuntimeError"):
        chain(StubChatModel(error=RuntimeError("quota")), StubChatModel(error=RuntimeError("down"))).generate("q")


def test_query_falls_back_to_second_provider(client):
    from app.deps import llm_dep
    from app.main import app

    app.dependency_overrides[llm_dep] = lambda: chain(
        StubChatModel(error=RuntimeError("503")), StubChatModel(reply="Groq answer [Source 1].")
    )
    upload(client, "cfs.txt", CFS_TEXT)
    body = client.post("/api/query", json={"question": "core symptoms"}).json()
    assert body["answer"] == "Groq answer [Source 1]."
    assert body["llm"] == "stub1"


def test_query_returns_excerpts_when_all_providers_fail(client):
    from app.deps import llm_dep
    from app.main import app

    app.dependency_overrides[llm_dep] = lambda: chain(StubChatModel(error=RuntimeError("x")))
    upload(client, "cfs.txt", CFS_TEXT)
    body = client.post("/api/query", json={"question": "What treatment uses pacing?"}).json()
    assert body["llm"] == "all LLMs failed"
    assert "pacing" in body["answer"]


def test_provider_order_from_settings(monkeypatch):
    from app.config import get_settings
    from app.rag import llm as llm_module

    settings = get_settings()
    monkeypatch.setattr(settings, "llm_providers", "groq,gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(settings, "groq_api_key", "")
    llm_module.get_llm.cache_clear()
    try:
        built = llm_module.get_llm()
        assert [m.name for m in built.models] == [f"gemini:{settings.gemini_model}"]  # groq skipped: no key

        monkeypatch.setattr(settings, "llm_providers", "gemini,openai")
        llm_module.get_llm.cache_clear()
        with pytest.raises(RuntimeError, match="openai"):
            llm_module.get_llm()
    finally:
        llm_module.get_llm.cache_clear()


def test_long_model_names_are_stored(client):
    from app.deps import llm_dep
    from app.main import app
    from app.rag.llm import LLM, ChatModel

    long_name = "groq:" + "x" * 120
    app.dependency_overrides[llm_dep] = lambda: LLM([ChatModel(long_name, StubChatModel(reply="Supported statement [Source 1]."))])
    upload(client, "cfs.txt", CFS_TEXT)
    resp = client.post("/api/query", json={"question": "core symptoms"})
    assert resp.status_code == 200
    assert resp.json()["llm"] == long_name
