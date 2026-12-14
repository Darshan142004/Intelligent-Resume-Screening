import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.models.candidate import Candidate
from app.models.skill import Skill
from app.models.matching import MatchingResult, SkillGap
from app.models.recommendation import Recommendation
from app.models.job import Job
from tests.conftest import get_or_create_skill

client = TestClient(app)


def test_get_candidates_unique_and_historical(db_session):
    """
    Test GET /api/v1/candidates with unique=true and unique=false.
    """
    skill = get_or_create_skill(db_session, "Python")

    cand1 = Candidate(
        name="Alex Smith",
        email="alex@example.com",
        skills=[skill]
    )
    cand2 = Candidate(
        name="Alex S.",
        email="alex@example.com",
        skills=[skill]
    )
    db_session.add_all([cand1, cand2])
    db_session.commit()

    # Unique query
    res_unique = client.get("/api/v1/candidates?unique=true")
    assert res_unique.status_code == 200
    data_unique = res_unique.json()
    emails = [c["email"] for c in data_unique]
    assert emails.count("alex@example.com") == 1

    # Historical query
    res_all = client.get("/api/v1/candidates?unique=false&limit=100")
    assert res_all.status_code == 200
    data_all = res_all.json()
    all_emails = [c["email"] for c in data_all]
    assert all_emails.count("alex@example.com") == 2


def test_delete_candidate_success_and_cascade(db_session):
    """
    Test DELETE /api/v1/candidates/{id} permanently deletes candidate
    and cascades to matching_results and candidate_skills.
    """
    skill = get_or_create_skill(db_session, "PostgreSQL")
    job = Job(title="Database Admin", company="DataCorp", description="PostgreSQL expert needed")
    db_session.add(job)
    db_session.commit()

    cand = Candidate(
        name="Charlie DeleteMe",
        email="charlie@example.com",
        skills=[skill]
    )
    db_session.add(cand)
    db_session.commit()

    # Create matching result
    mr = MatchingResult(
        candidate_id=cand.id,
        job_id=job.id,
        tfidf_score=0.5,
        semantic_score=0.5,
        skill_score=1.0,
        hybrid_score=0.6
    )
    db_session.add(mr)
    db_session.commit()

    cand_id = cand.id
    mr_id = mr.id

    # Call DELETE endpoint
    res = client.delete(f"/api/v1/candidates/{cand_id}")
    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert body["candidate_id"] == cand_id

    # Verify candidate is gone from DB
    deleted_cand = db_session.query(Candidate).filter(Candidate.id == cand_id).first()
    assert deleted_cand is None

    # Verify matching result was cascaded
    deleted_mr = db_session.query(MatchingResult).filter(MatchingResult.id == mr_id).first()
    assert deleted_mr is None


def test_delete_candidate_not_found():
    """
    Test DELETE /api/v1/candidates/{id} returns 404 for non-existent candidate.
    """
    res = client.delete("/api/v1/candidates/999999")
    assert res.status_code == 404
    assert "not found" in res.json()["detail"].lower()


def test_candidates_pagination_validation():
    """Verify negative skip or out-of-range limit returns 422."""
    assert client.get("/api/v1/candidates?skip=-1").status_code == 422
    assert client.get("/api/v1/candidates?limit=0").status_code == 422
    assert client.get("/api/v1/candidates?limit=999").status_code == 422


def test_ranking_does_not_mutate_db_candidate_skills(db_session):
    """Verify non-destructive skill aggregation does not mutate candidate_skills in DB."""
    skill_py = get_or_create_skill(db_session, "Python")
    skill_docker = get_or_create_skill(db_session, "Docker")

    job = Job(title="Platform Engineer", company="CloudCo", description="Python and Docker", required_skills=[skill_py, skill_docker])
    c1 = Candidate(name="Pat Full", email="pat.nondestruct@example.com", phone="1234567890", education="MCA", experience="3 yrs", raw_text="Experienced Python developer with production backend systems.", skills=[skill_py])
    c2 = Candidate(name="Pat", email="pat.nondestruct@example.com", raw_text="Docker notes.", skills=[skill_docker])
    db_session.add_all([job, c1, c2])
    db_session.commit()
    c1_id = c1.id

    res = client.get(f"/api/v1/ranking/job/{job.id}")
    assert res.status_code == 200

    db_session.expire_all()
    refreshed_c1 = db_session.query(Candidate).filter(Candidate.id == c1_id).first()
    assert [s.name for s in refreshed_c1.skills] == ["Python"]


def test_bulk_delete_candidates_success_and_preserves_unrelated(db_session):
    """
    Verify POST /api/v1/candidates/bulk-delete removes only selected candidates
    and their dependent records while preserving unselected candidates, jobs, and skills.
    """
    skill_py = get_or_create_skill(db_session, "Python")
    skill_sql = get_or_create_skill(db_session, "SQL")
    job = Job(
        title="Backend Engineer",
        company="SafeCorp",
        description="Python and SQL",
        required_skills=[skill_py, skill_sql],
    )
    db_session.add(job)
    db_session.commit()

    c1 = Candidate(name="Delete One", email="del1@example.com", skills=[skill_py])
    c2 = Candidate(name="Delete Two", email="del2@example.com", skills=[skill_sql])
    c3 = Candidate(name="Keep Me", email="keepme@example.com", skills=[skill_py, skill_sql])
    db_session.add_all([c1, c2, c3])
    db_session.commit()

    mr1 = MatchingResult(candidate_id=c1.id, job_id=job.id, tfidf_score=0.4, semantic_score=0.6, skill_score=0.5, hybrid_score=0.52)
    mr3 = MatchingResult(candidate_id=c3.id, job_id=job.id, tfidf_score=0.7, semantic_score=0.8, skill_score=1.0, hybrid_score=0.84)
    sg2 = SkillGap(candidate_id=c2.id, job_id=job.id, skill="Python", gap_type="missing_required")
    rec1 = Recommendation(candidate_id=c1.id, job_id=job.id, score=0.52, reason="Test")
    db_session.add_all([mr1, mr3, sg2, rec1])
    db_session.commit()

    c1_id, c2_id, c3_id = c1.id, c2.id, c3.id
    job_id = job.id
    mr1_id, mr3_id, sg2_id, rec1_id = mr1.id, mr3.id, sg2.id, rec1.id

    res = client.post(
        "/api/v1/candidates/bulk-delete",
        json={"candidate_ids": [c1_id, c2_id, c1_id]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    assert body["deleted_count"] == 2
    assert body["deleted_ids"] == [c1_id, c2_id]
    assert body["not_found_ids"] == []

    db_session.expire_all()
    assert db_session.query(Candidate).filter(Candidate.id == c1_id).first() is None
    assert db_session.query(Candidate).filter(Candidate.id == c2_id).first() is None
    assert db_session.query(MatchingResult).filter(MatchingResult.id == mr1_id).first() is None
    assert db_session.query(SkillGap).filter(SkillGap.id == sg2_id).first() is None
    assert db_session.query(Recommendation).filter(Recommendation.id == rec1_id).first() is None

    # Unrelated candidate, matching result, job, and skills remain intact
    assert db_session.query(Candidate).filter(Candidate.id == c3_id).first() is not None
    assert db_session.query(MatchingResult).filter(MatchingResult.id == mr3_id).first() is not None
    assert db_session.query(Job).filter(Job.id == job_id).first() is not None
    assert db_session.query(Skill).filter(Skill.name == "Python").first() is not None
    assert db_session.query(Skill).filter(Skill.name == "SQL").first() is not None


def test_bulk_delete_candidates_validation_and_not_found(db_session):
    """Verify invalid payloads return 422 and non-existent IDs return 404."""
    assert client.post("/api/v1/candidates/bulk-delete", json={"candidate_ids": []}).status_code == 422
    assert client.post("/api/v1/candidates/bulk-delete", json={"candidate_ids": [0]}).status_code == 422
    assert client.post("/api/v1/candidates/bulk-delete", json={"candidate_ids": [-5]}).status_code == 422

    res_missing = client.post("/api/v1/candidates/bulk-delete", json={"candidate_ids": [999998, 999999]})
    assert res_missing.status_code == 404


def test_bulk_delete_candidates_rolls_back_on_commit_failure(db_session, monkeypatch):
    """Verify failed commit rolls back the transaction so no selected candidates are deleted."""
    c1 = Candidate(name="Rollback One", email="rb1@example.com")
    c2 = Candidate(name="Rollback Two", email="rb2@example.com")
    db_session.add_all([c1, c2])
    db_session.commit()
    c1_id, c2_id = c1.id, c2.id

    from sqlalchemy.orm import Session as SASession
    original_commit = SASession.commit

    def failing_commit(self):
        raise RuntimeError("Simulated commit failure")

    monkeypatch.setattr(SASession, "commit", failing_commit)
    res = client.post("/api/v1/candidates/bulk-delete", json={"candidate_ids": [c1_id, c2_id]})
    monkeypatch.setattr(SASession, "commit", original_commit)

    assert res.status_code == 500
    db_session.expire_all()
    assert db_session.query(Candidate).filter(Candidate.id == c1_id).first() is not None
    assert db_session.query(Candidate).filter(Candidate.id == c2_id).first() is not None


