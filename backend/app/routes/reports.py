from typing import Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session
from app.database.database import get_db
from app.services.report_generator import ReportGeneratorService

router = APIRouter(prefix="/reports", tags=["Reports & Analytics"])
report_service = ReportGeneratorService()


@router.get(
    "/candidate-screening-summary",
    summary="Export Candidate Screening Summary CSV",
    response_class=Response
)
@router.get(
    "/screening-summary/csv",
    summary="Export Candidate Screening Summary CSV (Alias)",
    response_class=Response
)
def export_candidate_screening_summary_csv(
    job_id: Optional[int] = Query(None, description="Optional job ID to filter the screening report"),
    db: Session = Depends(get_db)
):
    """
    Exports a Candidate Screening Summary Report in CSV format.

    Features:
    - Sourced directly from persisted candidate, job, and matching records.
    - Fields included: Candidate ID & Name, Email, Job ID & Title, Company,
      Composite Hybrid Score, Semantic Proximity, Skill Overlap Score, TF-IDF Lexical Score,
      Matched and Missing Required Skills, Matched and Missing Preferred Skills, Evaluation Timestamp.
    - Encoded with UTF-8 BOM (\ufeff) for seamless compatibility with Microsoft Excel.
    """
    csv_bytes = report_service.generate_screening_summary_csv(db=db, job_id=job_id)

    date_stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    if job_id:
        filename = f"candidate_screening_summary_job_{job_id}_{date_stamp}.csv"
    else:
        filename = f"candidate_screening_summary_all_{date_stamp}.csv"

    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition"
        }
    )


@router.get(
    "/aggregate-skill-gap",
    summary="Export Aggregate Skill Gap Analytics PDF",
    response_class=Response
)
@router.get(
    "/skill-gap/pdf",
    summary="Export Aggregate Skill Gap Analytics PDF (Alias)",
    response_class=Response
)
def export_aggregate_skill_gap_pdf(
    job_id: Optional[int] = Query(None, description="Optional job ID to filter the skill gap report"),
    db: Session = Depends(get_db)
):
    """
    Exports an Aggregate Skill Gap Analytics Report in PDF format.

    Features:
    - High-level executive KPI cards (Unique Candidates, Positions Analyzed, Total Evaluations, Avg Hybrid Score).
    - Ranked table of critical missing required skills across active positions with deficiency rates.
    - Secondary table of missing preferred skills.
    - Analysis of prevalent technical competencies in the talent pool.
    - Position-by-position talent alignment summary with key missing competency callouts.
    - Formal methodology notes documenting the deterministic NLP hybrid scoring formula.
    - Multi-page header and running footer pagination.
    """
    pdf_bytes = report_service.generate_aggregate_skill_gap_pdf(db=db, job_id=job_id)

    date_stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    if job_id:
        filename = f"aggregate_skill_gap_analytics_job_{job_id}_{date_stamp}.pdf"
    else:
        filename = f"aggregate_skill_gap_analytics_all_{date_stamp}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition"
        }
    )
