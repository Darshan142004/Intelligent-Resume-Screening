from typing import Any, Dict, List, Optional, Tuple
import csv
import io
from datetime import datetime, timezone
from collections import defaultdict, Counter
import pymupdf
from fastapi import HTTPException, status
from sqlalchemy.orm import Session, selectinload
from app.models.candidate import Candidate
from app.models.job import Job
from app.models.matching import MatchingResult
from app.services.skill_gap import SkillGapAnalysisService
from app.services.matching_orchestrator import MatchingOrchestrationService


class ReportGeneratorService:
    """
    Service for generating structured candidate screening summary reports (CSV)
    and aggregate talent pool skill deficiency reports (PDF).

    Uses real persisted candidate, job, and matching data.
    """

    def __init__(
        self,
        skill_gap_service: Optional[SkillGapAnalysisService] = None,
        orchestrator: Optional[MatchingOrchestrationService] = None
    ):
        self.skill_gap_service = skill_gap_service or SkillGapAnalysisService()
        self.orchestrator = orchestrator or MatchingOrchestrationService()

    def _ensure_matching_results(
        self,
        db: Session,
        job_id: Optional[int] = None
    ) -> List[MatchingResult]:
        """
        Retrieves matching results for the specified job_id (or all jobs),
        evaluating and persisting rankings on the fly if needed.
        """
        # 1. Check if jobs exist
        if job_id is not None:
            job = (
                db.query(Job)
                .options(selectinload(Job.required_skills), selectinload(Job.preferred_skills))
                .filter(Job.id == job_id)
                .first()
            )
            if not job:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Job requisition with ID {job_id} not found."
                )
            target_jobs = [job]
        else:
            target_jobs = (
                db.query(Job)
                .options(selectinload(Job.required_skills), selectinload(Job.preferred_skills))
                .order_by(Job.id.asc())
                .all()
            )
            if not target_jobs:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No job requisitions found in the database. Please create job positions first."
                )

        # 2. Check candidates
        candidates = (
            db.query(Candidate)
            .options(selectinload(Candidate.skills))
            .all()
        )
        if not candidates:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No candidate profiles found in the database. Please upload candidate resumes first."
            )

        # 3. Query existing results
        query = (
            db.query(MatchingResult)
            .options(
                selectinload(MatchingResult.candidate).selectinload(Candidate.skills),
                selectinload(MatchingResult.job).selectinload(Job.required_skills),
                selectinload(MatchingResult.job).selectinload(Job.preferred_skills)
            )
        )
        if job_id is not None:
            query = query.filter(MatchingResult.job_id == job_id)

        results = query.all()

        # Ensure every unique representative candidate is evaluated for each target job
        unique_candidates = self.orchestrator.select_unique_representatives(candidates)
        unique_ids = {c.id for c in unique_candidates}

        job_cand_coverage = defaultdict(set)
        for r in results:
            job_cand_coverage[r.job_id].add(r.candidate_id)

        needs_refresh = False
        for j in target_jobs:
            if not unique_ids.issubset(job_cand_coverage.get(j.id, set())):
                self.orchestrator.rank_candidates_for_job(
                    db=db,
                    job=j,
                    candidates=candidates,
                    persist=True
                )
                needs_refresh = True

        if needs_refresh:
            results = query.all()

        # Keep results aligned to unique representative candidates only
        results = [r for r in results if r.candidate_id in unique_ids]

        if not results:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No matching evaluation results could be generated for the requested scope."
            )

        return results

    def generate_screening_summary_csv(
        self,
        db: Session,
        job_id: Optional[int] = None
    ) -> bytes:
        """
        Generates a Candidate Screening Summary Report in CSV format.
        Includes candidate ID/name/email, job ID/title/company, hybrid score,
        TF-IDF, semantic, skill overlap, matched & missing required/preferred skills.

        Prepends UTF-8 BOM (\ufeff) so Microsoft Excel opens it seamlessly.
        """
        results = self._ensure_matching_results(db=db, job_id=job_id)

        # Sort by Job Title ascending, then Hybrid Score descending
        results.sort(
            key=lambda r: (
                getattr(r.job, "title", "") or "",
                -(r.hybrid_score if r.hybrid_score is not None else 0.0)
            )
        )

        output = io.StringIO()
        # UTF-8 BOM for Microsoft Excel
        output.write('\ufeff')
        writer = csv.writer(output, dialect='excel', quoting=csv.QUOTE_MINIMAL)

        # Write header
        headers = [
            "Candidate ID",
            "Candidate Name",
            "Candidate Email",
            "Job ID",
            "Job Title",
            "Company",
            "Hybrid Match Score",
            "Hybrid Match (%)",
            "Semantic Similarity",
            "Skill Overlap Score",
            "TF-IDF Lexical Score",
            "Matched Required Skills",
            "Missing Required Skills",
            "Matched Preferred Skills",
            "Missing Preferred Skills",
            "Screening Date (UTC)"
        ]
        writer.writerow(headers)

        for record in results:
            cand = record.candidate
            job = record.job

            # Compute skill gap breakdown
            gap = self.skill_gap_service.analyze_candidate_job_gap(cand, job)

            matched_req = "; ".join(gap["matched_required_skills"]) if gap["matched_required_skills"] else "None"
            missing_req = "; ".join(gap["missing_required_skills"]) if gap["missing_required_skills"] else "None"
            matched_pref = "; ".join(gap["matched_preferred_skills"]) if gap["matched_preferred_skills"] else "None"
            missing_pref = "; ".join(gap["missing_preferred_skills"]) if gap["missing_preferred_skills"] else "None"

            created_str = record.created_at.strftime("%Y-%m-%d %H:%M:%S") if record.created_at else "N/A"

            row = [
                cand.id if cand else "N/A",
                cand.name if cand and cand.name else "Unnamed Candidate",
                cand.email if cand and cand.email else "N/A",
                job.id if job else "N/A",
                job.title if job and job.title else "N/A",
                job.company if job and job.company else "N/A",
                f"{record.hybrid_score:.4f}" if record.hybrid_score is not None else "0.0000",
                f"{record.hybrid_score * 100:.1f}%" if record.hybrid_score is not None else "0.0%",
                f"{record.semantic_score:.4f}" if record.semantic_score is not None else "0.0000",
                f"{record.skill_score:.4f}" if record.skill_score is not None else "0.0000",
                f"{record.tfidf_score:.4f}" if record.tfidf_score is not None else "0.0000",
                matched_req,
                missing_req,
                matched_pref,
                missing_pref,
                created_str
            ]
            writer.writerow(row)

        return output.getvalue().encode("utf-8")

    def generate_aggregate_skill_gap_pdf(
        self,
        db: Session,
        job_id: Optional[int] = None
    ) -> bytes:
        """
        Generates an Aggregate Skill Gap Analytics Report in PDF format.
        Features executive KPI cards, top required skill gaps across the pool,
        top preferred skill gaps, prevalent competencies, and job-by-job alignment.
        """
        # Ensure matching results and retrieve data
        results = self._ensure_matching_results(db=db, job_id=job_id)

        # Retrieve unique candidates
        all_candidates = (
            db.query(Candidate)
            .options(selectinload(Candidate.skills))
            .all()
        )
        unique_candidates = self.orchestrator.select_unique_representatives(all_candidates)
        total_unique_cands = len(unique_candidates)

        # Retrieve target jobs
        if job_id is not None:
            job = db.query(Job).filter(Job.id == job_id).first()
            target_jobs = [job] if job else []
            scope_desc = f"{job.title} — {job.company} (Job #{job.id})"
        else:
            target_jobs = (
                db.query(Job)
                .options(selectinload(Job.required_skills), selectinload(Job.preferred_skills))
                .order_by(Job.id.asc())
                .all()
            )
            scope_desc = f"All Positions ({len(target_jobs)} Requisitions, {total_unique_cands} Candidates)"

        # Calculate macro analytics
        total_evaluations = len(results)
        valid_hybrid = [r.hybrid_score for r in results if r.hybrid_score is not None]
        avg_hybrid = (sum(valid_hybrid) / len(valid_hybrid)) if valid_hybrid else 0.0

        valid_skills = [r.skill_score for r in results if r.skill_score is not None]
        avg_skill = (sum(valid_skills) / len(valid_skills)) if valid_skills else 0.0

        # Aggregation 1: Missing Required Skills
        missing_req_counts: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"missing_count": 0, "jobs": set()})
        # Aggregation 2: Missing Preferred Skills
        missing_pref_counts: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"missing_count": 0, "jobs": set()})

        for j in target_jobs:
            for c in unique_candidates:
                gap = self.skill_gap_service.analyze_candidate_job_gap(c, j)
                for s in gap["missing_required_skills"]:
                    missing_req_counts[s]["missing_count"] += 1
                    missing_req_counts[s]["jobs"].add(j.title)
                for s in gap["missing_preferred_skills"]:
                    missing_pref_counts[s]["missing_count"] += 1
                    missing_pref_counts[s]["jobs"].add(j.title)

        # Aggregation 3: Candidate Pool Prevalent Skills
        talent_skills_counter = Counter()
        for c in unique_candidates:
            for s in (c.skills or []):
                if getattr(s, "name", None):
                    talent_skills_counter[s.name] += 1

        # Aggregation 4: Per-Job Alignment Metrics
        job_alignment_list = []
        for j in target_jobs:
            job_results = [r for r in results if r.job_id == j.id]
            scores = [r.hybrid_score for r in job_results if r.hybrid_score is not None]
            avg_score = (sum(scores) / len(scores)) if scores else 0.0

            # Find top missing skill for this specific job
            job_missing_counter = Counter()
            for c in unique_candidates:
                gap = self.skill_gap_service.analyze_candidate_job_gap(c, j)
                for s in gap["missing_required_skills"]:
                    job_missing_counter[s] += 1
            top_missing = job_missing_counter.most_common(1)
            top_missing_str = f"{top_missing[0][0]} ({top_missing[0][1]} missing)" if top_missing else "None"

            req_count = len(j.required_skills) if j.required_skills else 0
            job_alignment_list.append({
                "id": j.id,
                "title": j.title,
                "company": j.company,
                "req_count": req_count,
                "candidates_eval": len(job_results),
                "avg_score": avg_score,
                "key_gap": top_missing_str
            })

        # Build PDF using SkillGapPDFBuilder
        builder = SkillGapPDFBuilder(
            title="Aggregate Skill Gap Analytics Report",
            scope_desc=scope_desc
        )

        # 1. KPI Cards
        builder.draw_kpi_cards([
            {"label": "CANDIDATES EVALUATED", "value": str(total_unique_cands)},
            {"label": "ACTIVE REQUISITIONS", "value": str(len(target_jobs))},
            {"label": "TOTAL EVALUATIONS", "value": str(total_evaluations)},
            {"label": "AVG HYBRID MATCH", "value": f"{avg_hybrid * 100:.1f}%"}
        ])

        # 2. Critical Required Skill Deficiencies Table
        builder.draw_section_header(
            title="1. Critical Required Skill Deficiencies",
            subtitle="Skills required by active positions but missing in applicant resumes"
        )
        sorted_req = sorted(
            missing_req_counts.items(),
            key=lambda x: x[1]["missing_count"],
            reverse=True
        )[:10]

        req_headers = ["Rank", "Required Skill", "Jobs Demanding", "Candidates Missing", "Deficiency Rate"]
        req_widths = [40.0, 150.0, 110.0, 110.0, 105.3]
        req_rows = []
        for idx, (skill_name, data) in enumerate(sorted_req, start=1):
            total_req_opps = len(data["jobs"]) * total_unique_cands
            rate = (data["missing_count"] / total_req_opps * 100) if total_req_opps > 0 else 0.0
            req_rows.append([
                f"#{idx}",
                skill_name,
                f"{len(data['jobs'])} position(s)",
                f"{data['missing_count']} candidates",
                f"{rate:.1f}%"
            ])

        if not req_rows:
            req_rows = [["—", "No required skill gaps identified", "—", "—", "0.0%"]]

        builder.draw_table(req_headers, req_widths, req_rows)

        # 3. Secondary / Preferred Skill Gaps Table
        builder.draw_section_header(
            title="2. Secondary Skill Gaps (Preferred Criteria)",
            subtitle="Optional skills listed as preferred qualifications across job descriptions"
        )
        sorted_pref = sorted(
            missing_pref_counts.items(),
            key=lambda x: x[1]["missing_count"],
            reverse=True
        )[:8]

        pref_headers = ["Rank", "Preferred Skill", "Jobs Listing", "Candidates Missing", "Deficiency Rate"]
        pref_widths = [40.0, 150.0, 110.0, 110.0, 105.3]
        pref_rows = []
        for idx, (skill_name, data) in enumerate(sorted_pref, start=1):
            total_pref_opps = len(data["jobs"]) * total_unique_cands
            rate = (data["missing_count"] / total_pref_opps * 100) if total_pref_opps > 0 else 0.0
            pref_rows.append([
                f"#{idx}",
                skill_name,
                f"{len(data['jobs'])} position(s)",
                f"{data['missing_count']} candidates",
                f"{rate:.1f}%"
            ])

        if not pref_rows:
            pref_rows = [["—", "No preferred skill gaps identified", "—", "—", "0.0%"]]

        builder.draw_table(pref_headers, pref_widths, pref_rows)

        # 4. Prevalent Technical Competencies Table
        builder.draw_section_header(
            title="3. Prevalent Competencies in Candidate Pool",
            subtitle="Most common technical skills extracted from parsed candidate resumes"
        )
        sorted_talent = talent_skills_counter.most_common(8)
        talent_headers = ["Rank", "Competency", "Candidates Holding", "Pool Prevalence", "Status"]
        talent_widths = [40.0, 150.0, 110.0, 110.0, 105.3]
        talent_rows = []
        for idx, (skill_name, count) in enumerate(sorted_talent, start=1):
            rate = (count / total_unique_cands * 100) if total_unique_cands > 0 else 0.0
            status_text = "Strong Supply" if rate >= 50.0 else "Moderate"
            talent_rows.append([
                f"#{idx}",
                skill_name,
                f"{count} candidate(s)",
                f"{rate:.1f}%",
                status_text
            ])

        if not talent_rows:
            talent_rows = [["—", "No skills extracted", "0", "0.0%", "—"]]

        builder.draw_table(talent_headers, talent_widths, talent_rows)

        # 5. Position-by-Position Alignment Matrix Table
        builder.draw_section_header(
            title="4. Position-by-Position Talent Alignment",
            subtitle="Screening summary and primary skill deficiency per requisition"
        )
        job_headers = ["ID", "Job Requisition", "Company", "Req. Skills", "Evaluated", "Avg Score", "Primary Skill Gap"]
        job_widths = [28.0, 130.0, 85.0, 52.0, 48.0, 52.0, 120.3]
        job_rows = []
        for item in job_alignment_list:
            job_rows.append([
                f"#{item['id']}",
                item["title"],
                item["company"],
                str(item["req_count"]),
                str(item["candidates_eval"]),
                f"{item['avg_score'] * 100:.1f}%",
                item["key_gap"]
            ])

        if not job_rows:
            job_rows = [["—", "No requisitions available", "—", "0", "0", "0.0%", "None"]]

        builder.draw_table(job_headers, job_widths, job_rows)

        # 6. Methodology & Notice
        builder.draw_methodology_box()

        return builder.finalize()


class SkillGapPDFBuilder:
    """
    Coordinates multi-page PDF document layout, typography, stat boxes,
    and structured tables using PyMuPDF.
    """

    def __init__(
        self,
        title: str = "Aggregate Skill Gap Analytics Report",
        scope_desc: str = "All Active Positions"
    ):
        self.doc = pymupdf.open()
        self.page_width = 595.3
        self.page_height = 841.9
        self.margin_x = 40.0
        self.margin_top = 40.0
        self.margin_bottom = 45.0
        self.content_width = self.page_width - (2 * self.margin_x)
        self.title = title
        self.scope_desc = scope_desc
        self.current_page: Optional[Any] = None
        self.y = 0.0
        self.new_page(is_first=True)

    def new_page(self, is_first: bool = False) -> None:
        """Adds a new page and renders the appropriate header."""
        self.current_page = self.doc.new_page(width=self.page_width, height=self.page_height)
        p = self.current_page

        if is_first:
            # Top primary navy banner
            p.draw_rect(
                pymupdf.Rect(0, 0, self.page_width, 68),
                color=(0.12, 0.23, 0.32),
                fill=(0.12, 0.23, 0.32)
            )
            p.insert_text(
                (self.margin_x, 28),
                "INTELLIGENT RESUME SCREENING & JOB MATCHING",
                fontsize=12,
                fontname="hebo",
                color=(1, 1, 1)
            )
            p.insert_text(
                (self.margin_x, 46),
                self.title,
                fontsize=10.5,
                fontname="helv",
                color=(0.88, 0.92, 0.96)
            )
            now_str = datetime.now(timezone.utc).strftime("%b %d, %Y %H:%M UTC")
            p.insert_text(
                (self.page_width - self.margin_x - 135, 36),
                f"Generated: {now_str}",
                fontsize=7.5,
                fontname="helv",
                color=(0.8, 0.85, 0.9)
            )
            self.y = 78

            # Scope badge card
            p.draw_rect(
                pymupdf.Rect(self.margin_x, self.y, self.page_width - self.margin_x, self.y + 20),
                color=(0.88, 0.91, 0.94),
                fill=(0.95, 0.97, 0.98)
            )
            p.draw_line(
                (self.margin_x, self.y),
                (self.margin_x, self.y + 20),
                color=(0.19, 0.36, 0.51),
                width=3.0
            )
            p.insert_text(
                (self.margin_x + 8, self.y + 13),
                f"REPORT SCOPE: {self.scope_desc}",
                fontsize=8,
                fontname="hebo",
                color=(0.19, 0.36, 0.51)
            )
            self.y += 28
        else:
            # Compact running header
            p.draw_rect(
                pymupdf.Rect(0, 0, self.page_width, 28),
                color=(0.12, 0.23, 0.32),
                fill=(0.12, 0.23, 0.32)
            )
            p.insert_text(
                (self.margin_x, 18),
                "Aggregate Skill Gap Analytics Report — Intelligent Resume Screening Using NLP",
                fontsize=8.5,
                fontname="hebo",
                color=(1, 1, 1)
            )
            self.y = 44

    def ensure_space(self, needed_height: float) -> None:
        """Checks if there is enough space on current page; otherwise breaks to new page."""
        if self.y + needed_height > self.page_height - self.margin_bottom:
            self.new_page(is_first=False)

    def draw_kpi_cards(self, cards: List[Dict[str, str]]) -> None:
        """Draws 4 horizontal KPI metric cards."""
        self.ensure_space(52.0)
        p = self.current_page
        count = len(cards)
        gap = 8.0
        total_gaps = gap * (count - 1)
        card_width = (self.content_width - total_gaps) / count
        card_height = 44.0

        for idx, card in enumerate(cards):
            card_x = self.margin_x + idx * (card_width + gap)
            rect = pymupdf.Rect(card_x, self.y, card_x + card_width, self.y + card_height)

            # Box background and subtle line
            p.draw_rect(rect, color=(0.88, 0.91, 0.94), fill=(0.97, 0.98, 0.99))
            p.draw_line(
                (card_x, self.y),
                (card_x + card_width, self.y),
                color=(0.19, 0.36, 0.51),
                width=2.0
            )

            # Large value
            p.insert_text(
                (card_x + 8, self.y + 20),
                card["value"],
                fontsize=13,
                fontname="hebo",
                color=(0.12, 0.16, 0.22)
            )

            # Label below
            p.insert_text(
                (card_x + 8, self.y + 34),
                card["label"],
                fontsize=6.5,
                fontname="hebo",
                color=(0.4, 0.45, 0.52)
            )

        self.y += card_height + 14.0

    def draw_section_header(self, title: str, subtitle: Optional[str] = None) -> None:
        """Renders a section header bar."""
        header_height = 24.0 if subtitle else 18.0
        self.ensure_space(header_height + 25.0)
        p = self.current_page

        p.draw_line(
            (self.margin_x, self.y),
            (self.margin_x, self.y + 14),
            color=(0.19, 0.36, 0.51),
            width=3.0
        )
        p.insert_text(
            (self.margin_x + 8, self.y + 11),
            title,
            fontsize=10,
            fontname="hebo",
            color=(0.12, 0.16, 0.22)
        )
        if subtitle:
            p.insert_text(
                (self.margin_x + 8, self.y + 21),
                subtitle,
                fontsize=7.5,
                fontname="helv",
                color=(0.42, 0.48, 0.55)
            )
            self.y += 26.0
        else:
            self.y += 18.0

    def draw_table(
        self,
        headers: List[str],
        col_widths: List[float],
        rows: List[List[str]]
    ) -> None:
        """
        Draws a structured table with header row and alternating row colors.
        Automatically breaks across pages if rows exceed page height.
        """
        header_height = 18.0
        row_height = 16.0

        def render_table_header(y_pos: float) -> float:
            p = self.current_page
            # Draw header row background
            header_rect = pymupdf.Rect(
                self.margin_x,
                y_pos,
                self.margin_x + self.content_width,
                y_pos + header_height
            )
            p.draw_rect(
                header_rect,
                color=(0.85, 0.88, 0.92),
                fill=(0.93, 0.95, 0.97)
            )

            # Insert column headers
            curr_x = self.margin_x
            for h_text, width in zip(headers, col_widths):
                p.insert_text(
                    (curr_x + 5, y_pos + 12),
                    h_text,
                    fontsize=7.5,
                    fontname="hebo",
                    color=(0.2, 0.25, 0.32)
                )
                curr_x += width
            return y_pos + header_height

        # Ensure space for header and at least 2 rows
        self.ensure_space(header_height + (row_height * 2))
        self.y = render_table_header(self.y)

        # Draw rows
        for r_idx, row in enumerate(rows):
            if self.y + row_height > self.page_height - self.margin_bottom:
                self.new_page(is_first=False)
                self.y = render_table_header(self.y)

            p = self.current_page
            is_alt = (r_idx % 2 == 1)
            fill_color = (0.975, 0.985, 0.995) if is_alt else (1.0, 1.0, 1.0)

            row_rect = pymupdf.Rect(
                self.margin_x,
                self.y,
                self.margin_x + self.content_width,
                self.y + row_height
            )
            p.draw_rect(row_rect, color=(0.9, 0.92, 0.94), fill=fill_color)

            curr_x = self.margin_x
            for c_idx, (cell_text, width) in enumerate(zip(row, col_widths)):
                # Truncate text if it exceeds column width
                max_chars = int(width / 4.8)
                display_text = str(cell_text)
                if len(display_text) > max_chars and max_chars > 3:
                    display_text = display_text[:max_chars - 3] + "..."

                font_name = "hebo" if c_idx == 0 or "%" in display_text else "helv"
                text_color = (0.15, 0.18, 0.24)
                if "%" in display_text and c_idx == len(row) - 1:
                    # Highlight rate: red/amber if high deficiency, green if prevalent
                    try:
                        val = float(display_text.replace("%", "").strip())
                        if val >= 50.0:
                            text_color = (0.75, 0.15, 0.15)
                    except ValueError:
                        pass

                p.insert_text(
                    (curr_x + 5, self.y + 11.5),
                    display_text,
                    fontsize=7.5,
                    fontname=font_name,
                    color=text_color
                )
                curr_x += width

            self.y += row_height

        self.y += 12.0  # Spacing after table

    def draw_methodology_box(self) -> None:
        """Draws the NLP hybrid scoring methodology and disclaimer callout box."""
        box_height = 48.0
        self.ensure_space(box_height + 10.0)
        p = self.current_page
        rect = pymupdf.Rect(self.margin_x, self.y, self.margin_x + self.content_width, self.y + box_height)

        p.draw_rect(rect, color=(0.88, 0.91, 0.94), fill=(0.96, 0.975, 0.99))
        p.draw_line(
            (self.margin_x, self.y),
            (self.margin_x, self.y + box_height),
            color=(0.19, 0.36, 0.51),
            width=2.5
        )

        p.insert_text(
            (self.margin_x + 8, self.y + 13),
            "METHODOLOGY & ALGORITHMIC SPECIFICATION",
            fontsize=7.5,
            fontname="hebo",
            color=(0.19, 0.36, 0.51)
        )
        p.insert_text(
            (self.margin_x + 8, self.y + 25),
            "Composite Score = 45% Dense Semantic Vectors (all-MiniLM-L6-v2) + 30% Skill Overlap + 25% Lexical TF-IDF Baseline.",
            fontsize=7,
            fontname="helv",
            color=(0.3, 0.35, 0.42)
        )
        p.insert_text(
            (self.margin_x + 8, self.y + 37),
            "Notice: Scores and skill gap breakdowns are algorithmic decision-support metrics generated from current database records.",
            fontsize=7,
            fontname="heit",
            color=(0.45, 0.5, 0.56)
        )

        self.y += box_height + 10.0

    def finalize(self) -> bytes:
        """Renders running page footers across all pages and returns PDF byte content."""
        total_pages = len(self.doc)
        for i, page in enumerate(self.doc):
            footer_y = self.page_height - 24.0
            line_y = self.page_height - 32.0

            page.draw_line(
                (self.margin_x, line_y),
                (self.page_width - self.margin_x, line_y),
                color=(0.88, 0.91, 0.94),
                width=0.5
            )
            page.insert_text(
                (self.margin_x, footer_y),
                "Confidential | Intelligent Resume Screening and Job Matching System Using NLP",
                fontsize=7,
                fontname="helv",
                color=(0.45, 0.5, 0.55)
            )
            page.insert_text(
                (self.page_width - self.margin_x - 55, footer_y),
                f"Page {i + 1} of {total_pages}",
                fontsize=7,
                fontname="hebo",
                color=(0.45, 0.5, 0.55)
            )

        return self.doc.tobytes()
