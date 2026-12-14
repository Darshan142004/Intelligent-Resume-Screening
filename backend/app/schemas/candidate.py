from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.job import SkillResponse


class CandidateBase(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    education: Optional[str] = None
    experience: Optional[str] = None
    projects: Optional[str] = None
    certifications: Optional[str] = None
    languages: Optional[str] = None


class CandidateCreate(CandidateBase):
    raw_text: Optional[str] = None
    resume_path: Optional[str] = None
    skills: List[str] = []


class CandidateResponse(CandidateBase):
    id: int
    raw_text: Optional[str] = None
    resume_path: Optional[str] = None
    created_at: datetime
    skills: List[SkillResponse] = []
    duplicate_count: Optional[int] = 1

    model_config = ConfigDict(from_attributes=True)


class CandidateExtractionResponse(BaseModel):
    id: int
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    education: Optional[str] = None
    experience: Optional[str] = None
    projects: Optional[str] = None
    certifications: Optional[str] = None
    languages: Optional[str] = None
    resume_path: Optional[str] = None
    skills: List[str] = []
    created_at: datetime
    extraction_status: str = "success"
    is_updated: bool = False

    model_config = ConfigDict(from_attributes=True)


class BulkUploadErrorItem(BaseModel):
    filename: str
    error: str


class BulkUploadSummary(BaseModel):
    total_files: int
    successful_files: int
    failed_files: int
    candidates_created: List[int] = []
    candidates: List[CandidateExtractionResponse] = []
    errors: List[BulkUploadErrorItem] = []


class BulkDeleteCandidatesRequest(BaseModel):
    candidate_ids: List[int] = Field(..., min_length=1, max_length=500)

    @field_validator("candidate_ids")
    @classmethod
    def validate_candidate_ids(cls, values: List[int]) -> List[int]:
        if not values:
            raise ValueError("At least one candidate ID must be provided.")
        if any(cid <= 0 for cid in values):
            raise ValueError("All candidate IDs must be positive integers.")
        return list(dict.fromkeys(values))


class BulkDeleteCandidatesResponse(BaseModel):
    success: bool = True
    deleted_count: int
    deleted_ids: List[int]
    not_found_ids: List[int] = []
    message: str
