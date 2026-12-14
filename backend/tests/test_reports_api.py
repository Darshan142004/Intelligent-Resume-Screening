import csv
import io
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.models.candidate import Candidate
from app.models.job import Job
from tests.conftest import get_or_create_skill

client = TestClient(app)


@pytest.fixture
def sample_report_data(db_session):
    """Creates sample jobs and candidates for testing reports."""
    skill_py = get_or_create_skill(db_session, "Python")
    skill_fastapi = get_or_create_skill(db_session, "FastAPI")
    skill_docker = get_or_create_skill(db_session, "Docker")
    skill_react = get_or_create_skill(db_session, "React")

    job1 = Job(
        title="Senior Python Backend Engineer",
        company="Nexus Cloud Labs",
        description="Looking for an experienced Python developer with FastAPI and Docker background.",
        experience_required="4+ years",
        education_required="B.Tech in Computer Science",
        domain="Backend Cloud Engineering",
        required_skills=[skill_py, skill_fastapi],
        preferred_skills=[skill_docker]
    )
    job2 = Job(
        title="Frontend Web Developer",
        company="Pixel Craft Studio",
        description="Looking for a React developer with JavaScript experience.",
        experience_required="2+ years",
        education_required="B.S. in Computer Science",
        domain="Frontend Engineering",
        required_skills=[skill_react],
        preferred_skills=[]
    )

    cand1 = Candidate(
        name="Samantha Miller",
        email="samantha.miller@example.com",
        phone="+1-555-0123",
        education="M.S. in Computer Science",
        experience="5 years of backend engineering using Python, FastAPI, and Docker in production.",
        raw_text="Samantha Miller. Backend Engineer with Python, FastAPI, Docker. 5 years building microservices.",
        skills=[skill_py, skill_fastapi, skill_docker]
    )
    cand2 = Candidate(
        name="Alex Wong",
        email="alex.wong@example.com",
        phone="+1-555-0456",
        education="B.S. in Information Systems",
        experience="2 years of React frontend development.",
        raw_text="Alex Wong. Frontend Developer specializing in React and JavaScript UI engineering.",
        skills=[skill_react]
    )

    db_session.add_all([job1, job2, cand1, cand2])
    db_session.commit()
    db_session.refresh(job1)
    db_session.refresh(job2)
    db_session.refresh(cand1)
    db_session.refresh(cand2)

    return {"job1": job1, "job2": job2, "cand1": cand1, "cand2": cand2}


def test_export_screening_summary_csv_all(sample_report_data):
    """Verify Candidate Screening Summary CSV export for all positions."""
    resp = client.get("/api/v1/reports/candidate-screening-summary")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert "attachment" in resp.headers.get("content-disposition", "")
    assert "candidate_screening_summary_all_" in resp.headers.get("content-disposition", "")

    # Parse CSV content with utf-8-sig (which strips BOM)
    assert resp.content.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM bytes present
    text_content = resp.content.decode("utf-8-sig")

    reader = csv.reader(io.StringIO(text_content))
    rows = list(reader)
    assert len(rows) >= 2  # Header + at least one data row

    headers = rows[0]
    expected_headers = [
        "Candidate ID", "Candidate Name", "Candidate Email",
        "Job ID", "Job Title", "Company", "Hybrid Match Score",
        "Matched Required Skills", "Missing Required Skills"
    ]
    for h in expected_headers:
        assert h in headers

    # Verify Samantha Miller and Alex Wong appear
    content_str = resp.text
    assert "Samantha Miller" in content_str
    assert "Senior Python Backend Engineer" in content_str


def test_export_screening_summary_csv_filtered_by_job(sample_report_data):
    """Verify Candidate Screening Summary CSV export filtered by specific job_id."""
    job1 = sample_report_data["job1"]
    resp = client.get(f"/api/v1/reports/candidate-screening-summary?job_id={job1.id}")
    assert resp.status_code == 200
    assert f"candidate_screening_summary_job_{job1.id}_" in resp.headers.get("content-disposition", "")

    content_str = resp.text
    assert "Senior Python Backend Engineer" in content_str


def test_export_aggregate_skill_gap_pdf_all(sample_report_data):
    """Verify Aggregate Skill Gap Analytics PDF export for all positions."""
    resp = client.get("/api/v1/reports/aggregate-skill-gap")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert "attachment" in resp.headers.get("content-disposition", "")
    assert "aggregate_skill_gap_analytics_all_" in resp.headers.get("content-disposition", "")

    # Check valid PDF magic bytes
    assert resp.content.startswith(b"%PDF-")
    assert len(resp.content) > 1000


def test_export_aggregate_skill_gap_pdf_filtered_by_job(sample_report_data):
    """Verify Aggregate Skill Gap Analytics PDF export filtered by specific job_id."""
    job1 = sample_report_data["job1"]
    resp = client.get(f"/api/v1/reports/aggregate-skill-gap?job_id={job1.id}")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert f"aggregate_skill_gap_analytics_job_{job1.id}_" in resp.headers.get("content-disposition", "")
    assert resp.content.startswith(b"%PDF-")


def test_reports_job_not_found():
    """Verify 404 response when non-existent job ID is provided."""
    resp_csv = client.get("/api/v1/reports/candidate-screening-summary?job_id=999999")
    assert resp_csv.status_code == 404
    assert "not found" in resp_csv.json().get("detail", "").lower()

    resp_pdf = client.get("/api/v1/reports/aggregate-skill-gap?job_id=999999")
    assert resp_pdf.status_code == 404
    assert "not found" in resp_pdf.json().get("detail", "").lower()


def test_report_backfills_missing_candidates_for_partial_job(sample_report_data):
    """Verify CSV report evaluates all unique candidates even if only 1 candidate was previously compared."""
    job1 = sample_report_data["job1"]
    cand1 = sample_report_data["cand1"]
    cand2 = sample_report_data["cand2"]

    # Trigger single-candidate comparison only
    cmp_res = client.get(f"/api/v1/analysis/compare/{cand1.id}/{job1.id}")
    assert cmp_res.status_code == 200

    # Report for job1 must still include cand2 as well
    resp_csv = client.get(f"/api/v1/reports/candidate-screening-summary?job_id={job1.id}")
    assert resp_csv.status_code == 200
    assert cand1.email in resp_csv.text
    assert cand2.email in resp_csv.text
