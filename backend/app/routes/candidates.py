import os
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import func
from app.database.database import get_db
from app.models.candidate import Candidate
from app.schemas.candidate import (
    CandidateResponse,
    BulkDeleteCandidatesRequest,
    BulkDeleteCandidatesResponse,
)
from app.services.matching_orchestrator import MatchingOrchestrationService
from app.services.resume_extractor import normalize_email

router = APIRouter(prefix="/candidates", tags=["Candidates"])
orchestrator = MatchingOrchestrationService()


@router.get("", response_model=List[CandidateResponse])
def get_candidates(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    unique: bool = Query(True, description="Return deduplicated representative candidates per normalized email"),
    db: Session = Depends(get_db)
):
    """
    Get extracted candidate profiles.
    When unique=True (default), groups candidates by normalized email and selects
    the best representative using deterministic fitness (identical to recruiter ranking).
    Candidates without an email remain independent.
    """
    if unique:
        candidates = (
            db.query(Candidate)
            .options(selectinload(Candidate.skills))
            .all()
        )
        if not candidates:
            return []
        representatives = orchestrator.select_unique_representatives(candidates)
        representatives.sort(key=lambda c: c.id)
        sliced = representatives[skip : skip + limit]
        return [
            CandidateResponse(
                id=r.id,
                name=r.name,
                email=r.email,
                phone=r.phone,
                education=r.education,
                experience=r.experience,
                projects=r.projects,
                certifications=r.certifications,
                languages=r.languages,
                raw_text=r.raw_text,
                resume_path=r.resume_path,
                created_at=r.created_at,
                skills=getattr(r, "_aggregated_skills", r.skills) or [],
                duplicate_count=getattr(r, "_duplicate_count", 1),
            )
            for r in sliced
        ]
    else:
        candidates = (
            db.query(Candidate)
            .options(selectinload(Candidate.skills))
            .order_by(Candidate.id.asc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        for c in candidates:
            setattr(c, "duplicate_count", 1)
        return candidates


@router.get("/{candidate_id}", response_model=CandidateResponse)
def get_candidate_profile(candidate_id: int, db: Session = Depends(get_db)):
    """
    Get candidate profile details by ID.
    Preloads skills and aggregates duplicate count and sibling skills in-memory.
    """
    candidate = (
        db.query(Candidate)
        .options(selectinload(Candidate.skills))
        .filter(Candidate.id == candidate_id)
        .first()
    )
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    # If the candidate has sibling profiles with the same normalized email, count them and aggregate skills in-memory
    dup_count = 1
    aggregated_skills = list(candidate.skills or [])
    if getattr(candidate, "email", None):
        norm_email = normalize_email(candidate.email)
        if norm_email:
            siblings = (
                db.query(Candidate)
                .options(selectinload(Candidate.skills))
                .filter(func.lower(Candidate.email) == norm_email)
                .all()
            )
            dup_count = len(siblings)
            existing_skill_ids = {s.id for s in aggregated_skills if hasattr(s, "id")}
            for s_cand in siblings:
                for s in (s_cand.skills or []):
                    s_id = getattr(s, "id", None)
                    if s_id and s_id not in existing_skill_ids:
                        existing_skill_ids.add(s_id)
                        aggregated_skills.append(s)

    return CandidateResponse(
        id=candidate.id,
        name=candidate.name,
        email=candidate.email,
        phone=candidate.phone,
        education=candidate.education,
        experience=candidate.experience,
        projects=candidate.projects,
        certifications=candidate.certifications,
        languages=candidate.languages,
        raw_text=candidate.raw_text,
        resume_path=candidate.resume_path,
        created_at=candidate.created_at,
        skills=aggregated_skills,
        duplicate_count=dup_count,
    )


def _remove_resume_file(resume_path: Optional[str]) -> None:
    """Safely remove an uploaded resume file from disk if present."""
    if not resume_path:
        return
    try:
        if os.path.isfile(resume_path):
            os.remove(resume_path)
    except Exception:
        pass


@router.post("/bulk-delete", response_model=BulkDeleteCandidatesResponse, status_code=status.HTTP_200_OK)
def bulk_delete_candidates(
    payload: BulkDeleteCandidatesRequest,
    db: Session = Depends(get_db)
):
    """
    Permanently delete multiple explicitly selected candidates in a single transaction.
    Cascades to candidate_skills, matching_results, skill_gaps, and recommendations.
    Preserves jobs, skills, and all unselected candidates.
    """
    candidates = (
        db.query(Candidate)
        .filter(Candidate.id.in_(payload.candidate_ids))
        .all()
    )
    if not candidates:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching candidate profiles found for deletion."
        )

    # Preserve requested order in deleted_ids
    found_by_id = {c.id: c for c in candidates}
    deleted_ids = [cid for cid in payload.candidate_ids if cid in found_by_id]
    not_found_ids = [cid for cid in payload.candidate_ids if cid not in found_by_id]
    resume_paths = [found_by_id[cid].resume_path for cid in deleted_ids if found_by_id[cid].resume_path]

    try:
        for cid in deleted_ids:
            db.delete(found_by_id[cid])
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete selected candidate profiles."
        ) from exc

    for path in resume_paths:
        _remove_resume_file(path)

    deleted_count = len(deleted_ids)
    noun = "candidate" if deleted_count == 1 else "candidates"
    return BulkDeleteCandidatesResponse(
        success=True,
        deleted_count=deleted_count,
        deleted_ids=deleted_ids,
        not_found_ids=not_found_ids,
        message=f"{deleted_count} {noun} permanently deleted."
    )


@router.delete("/{candidate_id}", status_code=status.HTTP_200_OK)
def delete_candidate(candidate_id: int, db: Session = Depends(get_db)):
    """
    Permanently delete a candidate from the system.
    Cascades to candidate_skills, matching_results, skill_gaps, and recommendations.
    Optionally removes uploaded resume file if present.
    """
    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Candidate with ID {candidate_id} not found."
        )

    cand_name = candidate.name or f"Candidate #{candidate.id}"
    resume_path = candidate.resume_path

    # Delete candidate record (cascades automatically via ON DELETE CASCADE)
    db.delete(candidate)
    db.commit()

    # Safely remove resume file if it exists
    _remove_resume_file(resume_path)

    return {
        "success": True,
        "message": f"Candidate #{candidate_id} ({cand_name}) was permanently deleted successfully.",
        "candidate_id": candidate_id
    }

