"""End-to-end QA checks with fictional PDF, DOCX, TXT and scanned PDF uploads."""

import argparse
import io
import json
import re
from dataclasses import dataclass
from unicodedata import normalize
from xml.sax.saxutils import escape
from zipfile import ZipFile

import pymupdf

from clinicarag_eval import ClinicaRAG, mentions, refused


def pdf(pages: list[str], scanned: bool = False) -> bytes:
    with pymupdf.open() as document:
        for text in pages:
            page = document.new_page()
            remaining = page.insert_textbox((46, 50, 540, 760), text, fontsize=12)
            if remaining < 0:
                raise ValueError("Synthetic text overflows a PDF page")
        if not scanned:
            return document.tobytes()
        with pymupdf.open() as image_document:
            for page in document:
                image = page.get_pixmap(dpi=160)
                image_document.new_page().insert_image(page.rect, pixmap=image)
            return image_document.tobytes(deflate=True)


def docx(paragraphs: list[str]) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs)
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", '''<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>''')
        archive.writestr("_rels/.rels", '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>''')
        archive.writestr("word/document.xml",
            f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    return buffer.getvalue()


def documents() -> dict[str, bytes]:
    return {
        "portfolio.pdf": pdf([
            "Fictional Portfolio\n\nPROJECTS\n"
            "|Orchid Inventory Console Github\nIndividual Project\nMar 2024 - Apr 2024\n"
            "Tracks greenhouse supplies and records missing items.\n"
            "Technologies / Tools Used : Rust, SQLite, GitHub\n"
            "Tidal Notebook | June 2025 - Present\nStores annotated tide observations from field trips.\n"
            "Tech Stack: Python, DuckDB\n"
            "May 2025 - Jun 2025\n"
            "Quartz Reading Room - Github January 2026\nHelps volunteers plan library shifts.\n"
            "TECHNICAL SKILLS\nLanguages: Rust and Python",
        ]),
        "operations.pdf": pdf([
            "Fictional Municipal Workshop\n\nOperations summary\n"
            "The east gate opens at 07:30. The west gate opens at 09:15.\n"
            "Contractors enter through the west gate. Deliveries use the east gate.\n"
            "Every exterior gate is locked at 18:00.",
            "Workshop Equipment\n\nAsset LQ-704 uses a 48 volt charger. Asset LQ-705 uses a 24 volt charger.\n"
            "The spare fuses for LQ-704 are in Bin F7. The spare fuses for LQ-705 are in Bin G2.\n"
            "A silver key opens the chemical cabinet. It is kept in Desk Drawer 6.",
        ]),
        "policy.docx": docx([
            "Fictional booking policy",
            "Standard reservations can be cancelled without charge up to 24 hours before the reservation.",
            "Group reservations require 72 hours' notice.",
            "After the deadline, standard reservations incur a 15 dollar fee.",
            "A group reservation after the deadline incurs a 60 dollar fee.",
            "All refunds are issued to the original payment method.",
        ]),
        "scanned.pdf": pdf([
            "Fictional emergency drill card\n\nThe north assembly point is Courtyard Delta.\n"
            "The south assembly point is Garage Echo.\n"
            "The drill coordinator can be reached at extension 642.",
        ], scanned=True),
        "service.txt": (
            "Fictional service desk runbook\n\n"
            "The on-call engineer is Mina. The office manager is Evan.\n"
            "Ticket SR-417 was closed after a cable replacement. Ticket SR-418 is awaiting approval.\n"
            "The help desk extension is 731. The help desk closes at 17:00.\n"
            "Backup retention lasts 28 days. Audit log retention lasts 90 days.\n"
            "Requests for spare monitors go to the hardware desk. The hardware desk is in Room B12.\n"
        ).encode(),
    }


@dataclass(frozen=True)
class Case:
    id: str
    file: str
    question: str
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    page: int | None = None
    list_answer: bool = False


CASES = [
    Case("portfolio-list", "portfolio.pdf", "what are the name of the project",
         ("Orchid Inventory Console", "Tidal Notebook", "Quartz Reading Room"),
         ("Mar 2024", "May 2025", "January 2026", "Github"), 1, True),
    Case("gate-east", "operations.pdf", "When does the east gate open?", ("07:30",), ("09:15",), 1),
    Case("gate-west", "operations.pdf", "When does the west gate open?", ("09:15",), ("07:30",), 1),
    Case("gate-contractor", "operations.pdf", "Which gate do contractors use?", ("west gate",), (), 1),
    Case("gate-south-absent", "operations.pdf", "When does the south gate open?"),
    Case("charger-704", "operations.pdf", "What voltage charger does LQ-704 use?", ("48 volt",), ("24 volt",), 2),
    Case("charger-705", "operations.pdf", "What voltage charger does LQ-705 use?", ("24 volt",), ("48 volt",), 2),
    Case("charger-706-absent", "operations.pdf", "What voltage charger does LQ-706 use?"),
    Case("fuses", "operations.pdf", "Where are the spare fuses for LQ-704?", ("F7",), ("G2",), 2),
    Case("key", "operations.pdf", "Where is the silver key kept?", ("Desk Drawer 6",), (), 2),
    Case("group-notice", "policy.docx", "How much notice do group reservations require?", ("72 hours",), ("24 hours",)),
    Case("standard-fee", "policy.docx", "What is the late cancellation fee for a standard reservation?", ("15 dollar",), ("60 dollar",)),
    Case("group-fee", "policy.docx", "What is the fee for a group reservation after the deadline?", ("60 dollar",), ("15 dollar",)),
    Case("refund", "policy.docx", "How are refunds issued?", ("original payment method",)),
    Case("refund-speed-absent", "policy.docx", "How many days does a refund take to arrive?"),
    Case("scan-north", "scanned.pdf", "Where is the north assembly point?", ("Courtyard Delta",), ("Garage Echo",), 1),
    Case("scan-south", "scanned.pdf", "Where is the south assembly point?", ("Garage Echo",), ("Courtyard Delta",), 1),
    Case("scan-contact", "scanned.pdf", "What is the extension for the drill coordinator?", ("642",), (), 1),
    Case("scan-parking-absent", "scanned.pdf", "How much does parking cost during the drill?"),
    Case("ticket-417", "service.txt", "What happened to ticket SR-417?", ("closed", "cable replacement"), ("awaiting approval",)),
    Case("ticket-418", "service.txt", "What happened to ticket SR-418?", ("awaiting approval",), ("cable replacement",)),
    Case("ticket-419-absent", "service.txt", "What happened to ticket SR-419?"),
    Case("backups", "service.txt", "How long do you retain backups?", ("28 days",), ("90 days",)),
    Case("logs", "service.txt", "How long are audit logs retained?", ("90 days",), ("28 days",)),
    Case("scope", "policy.docx", "What is the help desk extension?"),
    Case("manager", "service.txt", "Who is the office manager?", ("Evan",), ("Mina",)),
    Case("manager-email-absent", "service.txt", "What is the office manager's email address?"),
    Case("unrelated", "service.txt", "What is the capital of the Moon?"),
]


def failures(case: Case, result: dict) -> list[str]:
    answer, sources = normalize("NFKC", result["answer"]), result["sources"]
    answer = re.sub(r"\$\s*(\d+(?:\.\d+)?)", r"\1 dollar", answer)
    if not case.include:
        return [] if refused(answer) else ["answered an unsupported question"]
    if refused(answer):
        return ["refused a supported question"]

    problems = [f"missing {fact!r}" for fact in case.include if not mentions(answer, fact)]
    problems += [f"quoted conflicting or stray text {fact!r}" for fact in case.exclude if mentions(answer, fact)]

    cited = []
    for source_id in {int(value) for value in re.findall(r"(?:\[|【)\s*Source\s+(\d+)\s*(?:\]|】)", answer, re.IGNORECASE)}:
        if 0 < source_id <= len(sources):
            cited.append(sources[source_id - 1])
        else:
            problems.append(f"invalid citation {source_id}")

    evidence = [source["content"] for source in cited if source["filename"] == case.file
                and (case.page is None or source["page"] == case.page)]
    for fact in case.include:
        if not any(mentions(passage, fact) for passage in evidence):
            problems.append(f"no matching citation for {fact!r}")
    if case.list_answer:
        titles = [
            re.sub(r"^\d+\.\s*|\[Source \d+\]", "", line).strip()
            for line in answer.strip().splitlines()[1:]
        ]
        if titles != list(case.include):
            problems.append("project titles or ordering differ from the expected list")
    return problems


def streamed_answer(api: ClinicaRAG, question: str, doc_id: int) -> dict:
    response = api._call("POST", "/api/query/stream", json={
        "question": question, "top_k": 4, "document_ids": [doc_id],
    })
    events = {}
    for block in response.text.strip().split("\n\n"):
        first, _, data = block.partition("\ndata: ")
        if first in ("event: sources", "event: done", "event: error"):
            events[first.removeprefix("event: ")] = json.loads(data)
    if "error" in events or "done" not in events or "sources" not in events:
        raise RuntimeError(f"Stream did not finish for {question!r}")
    result = events["done"]
    if events["sources"]["sources"] != result["sources"]:
        raise RuntimeError(f"Stream citations changed for {question!r}")
    api.query_ids.append(result["id"])
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--stream", action="store_true", help="Use the same streaming API as the chat UI")
    parser.add_argument("--json", help="Optional path for a machine-readable result")
    parser.add_argument("--trace-retrieval", action="store_true", help="Record independent top-four search results and evidence coverage")
    args = parser.parse_args()
    api = ClinicaRAG(args.base_url)
    results = []
    try:
        if api.info()["llm"] != "retrieval_only":
            raise RuntimeError("Run the regression suite with LLM_PROVIDERS=none.")
        ids = {name: api.upload(name, data) for name, data in documents().items()}
        ready = api.wait_ready(list(ids.values()), timeout=120)
        for name, doc_id in ids.items():
            if ready[doc_id]["status"] != "ready":
                raise RuntimeError(f"{name} did not become ready")
        if not ready[ids["scanned.pdf"]]["ocr_pages"]:
            raise RuntimeError("The scanned fixture must be indexed through OCR")

        for case in CASES:
            trace = None
            if args.trace_retrieval:
                candidates = api.search(case.question, 4, [ids[case.file]])
                evidence_ranks = [
                    [i for i, source in enumerate(candidates, 1)
                     if (case.page is None or source["page"] == case.page) and mentions(source["content"], fact)]
                    for fact in case.include
                ]
                trace = {"candidates": candidates, "expected_fact_ranks": evidence_ranks}
            if args.stream:
                result = streamed_answer(api, case.question, ids[case.file])
            else:
                result, _ = api.ask(case.question, 4, [ids[case.file]])
            issues = failures(case, result)
            results.append({
                "id": case.id, "question": case.question, "answerable": bool(case.include),
                "document": case.file, "expected_facts": case.include,
                "answer": result["answer"], "answer_mode": result["llm"],
                "sources": result["sources"], "retrieval": trace, "issues": issues,
            })
            print(f"{'FAIL' if issues else 'PASS'} {case.id}: {'; '.join(issues)}")
    finally:
        api.cleanup()
        api.http.close()
    passed = sum(not row["issues"] for row in results)
    print(f"{passed}/{len(results)} checks passed.")
    if args.trace_retrieval:
        supported = [row["retrieval"]["expected_fact_ranks"] for row in results if row["answerable"]]
        hits = sum(any(ranks) for ranks in supported)
        complete = sum(all(ranks) for ranks in supported)
        mrr = sum(1 / min(rank for ranks in group for rank in ranks) for group in supported if any(group))
        print(f"Evidence hit@4: {hits}/{len(supported)}; full evidence coverage@4: {complete}/{len(supported)}; MRR@4: {mrr / len(supported):.3f}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as report:
            json.dump(results, report, indent=2)
    return int(passed != len(results))


if __name__ == "__main__":
    raise SystemExit(main())
