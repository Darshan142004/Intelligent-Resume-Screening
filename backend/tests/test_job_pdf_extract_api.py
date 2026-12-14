import io
import os
import zlib
import struct
import pymupdf
from fastapi.testclient import TestClient

from app.main import app
from app.models.candidate import Candidate
from app.models.job import Job
from app.services.job_pdf_extractor import MAX_JOB_PDF_SIZE
from tests.conftest import get_or_create_skill

client = TestClient(app)


def _create_text_pdf(pages: list[str]) -> bytes:
    """Build a valid multi-page text-based PDF in memory using PyMuPDF."""
    doc = pymupdf.open()
    for page_text in pages:
        page = doc.new_page()
        page.insert_text((50, 50), page_text)
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


def _create_blank_pdf() -> bytes:
    """Build a valid PDF with a blank page and no extractable text."""
    doc = pymupdf.open()
    doc.new_page()
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


def _create_minimal_png_bytes(width: int = 2, height: int = 2) -> bytes:
    """Build a minimal valid PNG image in memory without external dependencies."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_rows = b"".join(b"\x00" + (b"\xff\x00\x00" * width) for _ in range(height))
    idat = zlib.compress(raw_rows)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _create_image_only_pdf() -> bytes:
    """Build a PDF containing only a raster image (simulating a scanned PDF without OCR text)."""
    doc = pymupdf.open()
    page = doc.new_page()
    png_bytes = _create_minimal_png_bytes()
    page.insert_image(pymupdf.Rect(50, 50, 200, 200), stream=png_bytes)
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


def test_extract_valid_single_page_pdf_and_normalize_whitespace(db_session):
    """Scenario 1: Valid text PDF extracts normalized text without creating a job or persisting files."""
    jobs_before = db_session.query(Job).count()
    pdf_bytes = _create_text_pdf([
        "Senior   Python   Engineer\n\n\n\nResponsibilities:\tBuild  FastAPI   microservices.\nRequire PostgreSQL and Docker."
    ])

    res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("backend_jd.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["filename"] == "backend_jd.pdf"
    assert "Senior Python Engineer" in data["extracted_text"]
    assert "Build FastAPI microservices." in data["extracted_text"]
    assert "   " not in data["extracted_text"]
    assert "\n\n\n" not in data["extracted_text"]
    assert data["character_count"] == len(data["extracted_text"])

    # Extracting text must not create a job record or leave uploaded PDFs on disk
    assert db_session.query(Job).count() == jobs_before
    assert not os.path.exists(os.path.join(os.getcwd(), "uploads", "jobs", "backend_jd.pdf"))


def test_extract_multipage_pdf():
    """Scenario 2: Multi-page PDF extracts readable text across all pages."""
    pdf_bytes = _create_text_pdf([
        "Role Overview: Cloud Platform Engineer\nDesign resilient Kubernetes clusters.",
        "Required Qualifications:\n3+ years with Python, Terraform, and AWS.",
        "Preferred Skills:\nExperience with Prometheus monitoring and CI/CD pipelines.",
    ])

    res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("multipage_jd.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    text = res.json()["extracted_text"]
    assert "Cloud Platform Engineer" in text
    assert "Python, Terraform, and AWS" in text
    assert "Prometheus monitoring" in text


def test_extract_invalid_file_formats_rejected():
    """Scenario 3: Non-PDF file formats (.txt, .docx) are rejected with HTTP 400."""
    txt_res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("jd.txt", b"Senior Engineer role", "text/plain")},
    )
    assert txt_res.status_code == 400
    assert "Only PDF (.pdf) files are supported" in txt_res.json()["detail"]

    docx_res = client.post(
        "/api/v1/jobs/extract-description",
        files={
            "file": (
                "jd.docx",
                b"PK\x03\x04fake docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert docx_res.status_code == 400
    assert ".docx" in docx_res.json()["detail"]


def test_extract_corrupted_pdf_rejected():
    """Scenario 4: Corrupted PDF bytes return HTTP 422 with an informative error."""
    res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("corrupted.pdf", b"%PDF-1.4\nnot-a-valid-pdf-stream", "application/pdf")},
    )
    assert res.status_code == 422
    assert "corrupted.pdf" in res.json()["detail"]


def test_extract_empty_pdf_rejected():
    """Scenario 5: Both 0-byte uploads (400) and blank PDFs without text (422) are rejected."""
    zero_res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("zero.pdf", b"", "application/pdf")},
    )
    assert zero_res.status_code == 400
    assert "empty" in zero_res.json()["detail"].lower()

    blank_res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("blank.pdf", _create_blank_pdf(), "application/pdf")},
    )
    assert blank_res.status_code == 422
    assert "no extractable text" in blank_res.json()["detail"].lower()


def test_extract_scanned_image_only_pdf_rejected():
    """Scenario 6: Image-only/scanned PDFs without a text layer fail gracefully with HTTP 422."""
    image_pdf = _create_image_only_pdf()
    res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("scanned_jd.pdf", image_pdf, "application/pdf")},
    )
    assert res.status_code == 422
    assert "scanned image or empty" in res.json()["detail"].lower()


def test_extract_oversized_pdf_rejected():
    """Scenario 7: PDFs exceeding 10MB are rejected with HTTP 400."""
    oversized_bytes = b"%PDF-1.4\n" + (b"0" * (MAX_JOB_PDF_SIZE + 1))
    res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("huge_jd.pdf", oversized_bytes, "application/pdf")},
    )
    assert res.status_code == 400
    assert "10MB" in res.json()["detail"]


def test_end_to_end_extracted_and_manual_job_creation_listing_and_matching(db_session):
    """
    Scenarios 8, 9, 10, 11, 12:
    - Extract text from PDF, edit it, and save via POST /api/v1/jobs.
    - Also create a manual job via POST /api/v1/jobs.
    - Verify both appear in GET /api/v1/jobs.
    - Verify ranking and candidate-job comparison work identically on the PDF-extracted job.
    """
    # 1. Extract from PDF
    pdf_bytes = _create_text_pdf([
        "Data Platform Engineer\nBuild ETL pipelines using Python, PostgreSQL, and Apache Spark."
    ])
    extract_res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("data_platform.pdf", pdf_bytes, "application/pdf")},
    )
    assert extract_res.status_code == 200
    extracted_text = extract_res.json()["extracted_text"]

    # 2. Simulate recruiter editing extracted text before saving
    edited_description = f"{extracted_text}\nCollaborate with ML and analytics teams using Docker."

    pdf_job_res = client.post(
        "/api/v1/jobs",
        json={
            "title": "Data Platform Engineer",
            "company": "DataFlow Corp",
            "description": edited_description,
            "experience_required": "3-5 years",
            "education_required": "B.Tech / MCA",
            "domain": "Data Engineering",
            "required_skills": ["Python", "PostgreSQL", "Docker"],
            "preferred_skills": ["Kubernetes"],
        },
    )
    assert pdf_job_res.status_code == 201
    pdf_job = pdf_job_res.json()
    assert pdf_job["description"] == edited_description

    # 3. Create manual job
    manual_job_res = client.post(
        "/api/v1/jobs",
        json={
            "title": "Manual QA Engineer",
            "company": "QualityWorks",
            "description": "Write automated regression test suites in Python and pytest.",
            "required_skills": ["Python"],
            "preferred_skills": [],
        },
    )
    assert manual_job_res.status_code == 201
    manual_job = manual_job_res.json()

    # 4. Both appear in existing job list
    list_res = client.get("/api/v1/jobs?limit=500")
    assert list_res.status_code == 200
    listed_ids = {j["id"] for j in list_res.json()}
    assert pdf_job["id"] in listed_ids
    assert manual_job["id"] in listed_ids

    # 5. Candidate-job matching & ranking work on the PDF-extracted job
    skill_py = get_or_create_skill(db_session, "Python")
    skill_pg = get_or_create_skill(db_session, "PostgreSQL")
    cand = Candidate(
        name="Elena Vance",
        email="elena.vance.pdfjd@example.com",
        raw_text="Senior Data Engineer building ETL pipelines with Python, PostgreSQL, and Apache Spark.",
        skills=[skill_py, skill_pg],
    )
    db_session.add(cand)
    db_session.commit()

    rank_res = client.get(f"/api/v1/ranking/job/{pdf_job['id']}")
    assert rank_res.status_code == 200
    ranked_items = rank_res.json()
    cand_rank = next((item for item in ranked_items if item["candidate_id"] == cand.id), None)
    assert cand_rank is not None
    assert 0.0 < cand_rank["tfidf_score"] <= 1.0
    assert 0.0 < cand_rank["semantic_score"] <= 1.0
    assert 0.0 < cand_rank["skill_score"] <= 1.0
    assert 0.0 < cand_rank["hybrid_score"] <= 1.0
    assert set(cand_rank["matched_required_skills"]) == {"Python", "PostgreSQL"}
    assert cand_rank["missing_required_skills"] == ["Docker"]

    cmp_res = client.get(f"/api/v1/analysis/compare/{cand.id}/{pdf_job['id']}")
    assert cmp_res.status_code == 200
    cmp_data = cmp_res.json()
    assert cmp_data["hybrid_score"] == cand_rank["hybrid_score"]
    assert cmp_data["missing_preferred_skills"] == ["Kubernetes"]


def test_extract_all_structured_job_fields_labeled_pdf():
    """Verify all 8 job fields are accurately extracted and skills separated/normalized."""
    pdf_bytes = _create_text_pdf([
        (
            "Job Title: Senior Full Stack Engineer\n"
            "Company: TechCorp Systems\n"
            "Experience Required: 3-5 years\n"
            "Education Required: B.Tech / MCA / M.Tech\n"
            "Domain: Software Engineering\n\n"
            "Job Description:\n"
            "Design scalable backend APIs and responsive React frontends.\n\n"
            "Required Technical Skills: py, FastAPI, postgres, Docker\n"
            "Preferred Technical Skills: k8s, Redis, TypeScript"
        )
    ])

    res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("full_structured_jd.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["title"] == "Senior Full Stack Engineer"
    assert data["company"] == "TechCorp Systems"
    assert data["experience_required"] == "3-5 years"
    assert data["education_required"] == "B.Tech / MCA / M.Tech"
    assert data["domain"] == "Software Engineering"
    assert "Design scalable backend APIs" in data["description"]
    assert data["description"] == data["extracted_text"]
    assert set(data["required_skills"]) == {"Python", "FastAPI", "PostgreSQL", "Docker"}
    assert set(data["preferred_skills"]) == {"Kubernetes", "Redis", "TypeScript"}
    assert data["missing_fields"] == []


def test_extract_sectioned_jd_and_header_title_company():
    """Verify extraction from realistic prose/sectioned JD PDFs without explicit key-value labels."""
    pdf_bytes = _create_text_pdf([
        (
            "Backend Platform Engineer at CloudNine Labs\n\n"
            "Overview:\n"
            "Join our Cloud Infrastructure team to build reliable distributed systems.\n\n"
            "Requirements:\n"
            "- 4+ years of backend engineering experience\n"
            "- Bachelor of Technology in Computer Science\n"
            "- Strong proficiency in Python, Django, and SQL\n\n"
            "Nice to Have:\n"
            "- Experience with Docker, Kubernetes, and AWS (is a plus)\n"
            "- Familiarity with Python"
        )
    ])

    res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("sectioned_jd.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["title"] == "Backend Platform Engineer"
    assert data["company"] == "CloudNine Labs"
    assert data["experience_required"] == "4+ years"
    assert "Bachelor of Technology" in data["education_required"]
    assert data["domain"] == "Cloud Infrastructure"
    assert set(data["required_skills"]) == {"Python", "Django", "SQL"}
    # Python appeared in both Required and Nice to Have -> stays in Required only
    assert set(data["preferred_skills"]) == {"AWS", "Docker", "Kubernetes"}
    assert data["missing_fields"] == []


def test_extract_missing_fields_returns_empty_without_guessing():
    """Verify unidentifiable fields return empty values and are listed in missing_fields."""
    pdf_bytes = _create_text_pdf([
        (
            "Role Overview\n"
            "We are looking for a motivated teammate to help coordinate cross-functional planning,\n"
            "prepare weekly status summaries, and support internal operations."
        )
    ])

    res = client.post(
        "/api/v1/jobs/extract-description",
        files={"file": ("minimal_prose_jd.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    data = res.json()
    assert "cross-functional planning" in data["description"]
    assert data["title"] == ""
    assert data["company"] == ""
    assert data["experience_required"] == ""
    assert data["education_required"] == ""
    assert data["domain"] == ""
    assert data["required_skills"] == []
    assert data["preferred_skills"] == []
    assert set(data["missing_fields"]) == {
        "title",
        "company",
        "experience_required",
        "education_required",
        "domain",
        "required_skills",
        "preferred_skills",
    }
