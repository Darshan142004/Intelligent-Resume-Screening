from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, field_validator


class SkillBase(BaseModel):
    name: str
    category: Optional[str] = "technical"


class SkillCreate(SkillBase):
    pass


class SkillResponse(SkillBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class JobBase(BaseModel):
    title: str
    company: str
    description: str
    experience_required: Optional[str] = None
    education_required: Optional[str] = None
    domain: Optional[str] = None

    @field_validator("title", "company", "description")
    @classmethod
    def validate_non_empty_text(cls, v: str, info) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError(f"Field '{info.field_name}' cannot be empty or whitespace only.")
        return cleaned


class JobCreate(JobBase):
    required_skills: List[str] = []
    preferred_skills: List[str] = []


class JobUpdate(BaseModel):
    title: Optional[str] = None
    company: Optional[str] = None
    description: Optional[str] = None
    experience_required: Optional[str] = None
    education_required: Optional[str] = None
    domain: Optional[str] = None
    required_skills: Optional[List[str]] = None
    preferred_skills: Optional[List[str]] = None

    @field_validator("title", "company", "description")
    @classmethod
    def validate_optional_non_empty_text(cls, v: Optional[str], info) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError(f"Field '{info.field_name}' cannot be empty or whitespace only.")
        return cleaned


class JobResponse(JobBase):
    id: int
    created_at: datetime
    required_skills: List[SkillResponse] = []
    preferred_skills: List[SkillResponse] = []

    model_config = ConfigDict(from_attributes=True)


class JobDescriptionExtractResponse(BaseModel):
    extracted_text: str
    description: str = ""
    filename: str
    character_count: int
    title: str = ""
    company: str = ""
    experience_required: str = ""
    education_required: str = ""
    domain: str = ""
    required_skills: List[str] = []
    preferred_skills: List[str] = []
    missing_fields: List[str] = []
