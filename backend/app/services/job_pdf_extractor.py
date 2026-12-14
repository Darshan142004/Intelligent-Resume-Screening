import re
from typing import Any, Dict, List, Optional, Tuple
from app.services.resume_parser import parse_pdf, ResumeParsingError
from app.services.skill_vocabulary import extract_skills_from_text, normalize_skill

MAX_JOB_PDF_SIZE = 10 * 1024 * 1024  # 10 MB

# Explicit key-value line patterns
_TITLE_LABEL_RE = re.compile(
    r"^(?:job\s*title|position\s*title|role\s*title|job\s*role|position|designation|role|title)\s*[:\-–—]\s*(.+)$",
    re.IGNORECASE,
)
_COMPANY_LABEL_RE = re.compile(
    r"^(?:company\s*name|hiring\s*entity|hiring\s*company|company|organization|organisation|employer|client)\s*[:\-–—]\s*(.+)$",
    re.IGNORECASE,
)
_EXPERIENCE_LABEL_RE = re.compile(
    r"^(?:experience\s*required|required\s*experience|work\s*experience|minimum\s*experience|min\.?\s*experience|experience)\s*[:\-–—]\s*(.+)$",
    re.IGNORECASE,
)
_EDUCATION_LABEL_RE = re.compile(
    r"^(?:education\s*required|required\s*education|academic\s*qualifications?|minimum\s*qualifications?|education|qualifications?|degree)\s*[:\-–—]\s*(.+)$",
    re.IGNORECASE,
)
_DOMAIN_LABEL_RE = re.compile(
    r"^(?:domain|industry|department|functional\s*area|practice|sector)\s*[:\-–—]\s*(.+)$",
    re.IGNORECASE,
)

_REQUIRED_SKILLS_INLINE_RE = re.compile(
    r"^(?:required\s*(?:technical\s*)?skills|mandatory\s*skills|must[- ]have\s*skills|core\s*skills|key\s*skills|skills\s*required)\s*[:\-–—]\s*(.+)$",
    re.IGNORECASE,
)
_PREFERRED_SKILLS_INLINE_RE = re.compile(
    r"^(?:preferred\s*(?:technical\s*)?skills|nice[- ]to[- ]have\s*skills|good[- ]to[- ]have\s*skills|desired\s*skills|bonus\s*skills|optional\s*skills|additional\s*skills)\s*[:\-–—]\s*(.+)$",
    re.IGNORECASE,
)

# Section headings for skill classification
_REQUIRED_SECTION_RE = re.compile(
    r"^(?:required\s*(?:technical\s*)?skills|mandatory\s*skills|must[- ]have(?:\s*skills)?|core\s*(?:skills|competencies)|essential\s*(?:skills|qualifications)|technical\s*requirements|required\s*qualifications|minimum\s*qualifications|skills\s*required|requirements|what\s+we(?:'re|\s+are)\s+looking\s+for|what\s+you\s+bring)\b[:\-–—]?\s*$",
    re.IGNORECASE,
)
_PREFERRED_SECTION_RE = re.compile(
    r"^(?:preferred\s*(?:technical\s*)?skills|preferred\s*qualifications|nice[- ]to[- ]have(?:\s*skills)?|good[- ]to[- ]have(?:\s*skills)?|desired\s*skills|bonus(?:\s*skills)?|optional\s*skills|additional\s*skills|plus(?:\s*skills)?)\b[:\-–—]?\s*$",
    re.IGNORECASE,
)
_OTHER_SECTION_RE = re.compile(
    r"^(?:job\s*description|overview|role\s*overview|about\s+(?:the\s+)?(?:role|job|position|company|us)|responsibilities|key\s*responsibilities|duties|benefits|perks|compensation|salary|location|how\s+to\s+apply)\b[:\-–—]?\s*$",
    re.IGNORECASE,
)

_PREFERRED_CUE_RE = re.compile(
    r"\b(?:preferred|nice[- ]to[- ]have|good[- ]to[- ]have|bonus|optional|is\s+a\s+plus|would\s+be\s+a\s+plus|advantageous)\b",
    re.IGNORECASE,
)

# Experience patterns
_EXP_RANGE_RE = re.compile(
    r"\b(\d{1,2}\s*(?:-|to|–|—)\s*\d{1,2}\s*\+?\s*(?:years?|yrs?))\b",
    re.IGNORECASE,
)
_EXP_PLUS_RE = re.compile(
    r"\b(\d{1,2}\s*\+\s*(?:years?|yrs?))\b",
    re.IGNORECASE,
)
_EXP_MIN_RE = re.compile(
    r"\b(?:minimum|min\.?|at\s+least)\s+(\d{1,2}\s*\+?\s*(?:years?|yrs?))\b",
    re.IGNORECASE,
)
_EXP_OF_RE = re.compile(
    r"\b(\d{1,2}\s*(?:years?|yrs?))\s+of\s+(?:relevant\s+|industry\s+|professional\s+|work\s+|hands[- ]on\s+)?experience\b",
    re.IGNORECASE,
)

# Degree patterns (case-sensitive for dotted abbreviations like B.E./M.E./B.S./M.S. to avoid matching pronouns)
_DEGREE_REGEXES = [
    re.compile(r"\b(?:B\.?\s?Tech|Bachelor\s+of\s+Technology)\b", re.IGNORECASE),
    re.compile(r"\b(?:M\.?\s?Tech|Master\s+of\s+Technology)\b", re.IGNORECASE),
    re.compile(r"\b(?:B\.?\s?E\.|Bachelor\s+of\s+Engineering)\b"),
    re.compile(r"\b(?:M\.?\s?E\.|Master\s+of\s+Engineering)\b"),
    re.compile(r"\b(?:B\.?\s?S\.|B\.?\s?Sc\.?|Bachelor\s+of\s+Science)\b"),
    re.compile(r"\b(?:M\.?\s?S\.|M\.?\s?Sc\.?|Master\s+of\s+Science)\b"),
    re.compile(r"\b(?:B\.?\s?C\.?\s?A\.?|Bachelor\s+of\s+Computer\s+Applications)\b", re.IGNORECASE),
    re.compile(r"\b(?:M\.?\s?C\.?\s?A\.?|Master\s+of\s+Computer\s+Applications)\b", re.IGNORECASE),
    re.compile(r"\b(?:M\.?\s?B\.?\s?A\.?)\b", re.IGNORECASE),
    re.compile(r"\b(?:Ph\.?\s?D\.?)\b", re.IGNORECASE),
    re.compile(r"\bBachelor(?:'s)?(?:\s+degree)?(?:\s+in\s+[A-Za-z &/]+)?\b", re.IGNORECASE),
    re.compile(r"\bMaster(?:'s)?(?:\s+degree)?(?:\s+in\s+[A-Za-z &/]+)?\b", re.IGNORECASE),
]

_ROLE_KEYWORDS = {
    "engineer", "developer", "architect", "analyst", "scientist", "manager",
    "lead", "specialist", "consultant", "designer", "administrator", "intern",
    "officer", "director", "coordinator", "programmer", "tester", "devops", "sre",
}

_KNOWN_DOMAINS = [
    "Software Engineering",
    "Software Development",
    "Data Engineering",
    "Data Science",
    "Machine Learning",
    "Artificial Intelligence",
    "Cloud Computing",
    "Cloud Infrastructure",
    "Cybersecurity",
    "Information Security",
    "Web Development",
    "Mobile Development",
    "Quality Assurance",
    "DevOps",
    "FinTech",
    "HealthTech",
    "Healthcare IT",
    "E-Commerce",
    "Enterprise Software",
]

_LOCATION_OR_TYPE_WORDS = {
    "remote", "hybrid", "onsite", "on-site", "full-time", "full time",
    "part-time", "part time", "contract", "internship",
}


def normalize_job_description_text(raw_text: str) -> str:
    """
    Normalize whitespace and redundant line breaks from extracted PDF text
    while preserving paragraph boundaries and meaningful job description content.
    """
    if not raw_text:
        return ""

    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")

    normalized_lines = []
    for line in text.split("\n"):
        cleaned = re.sub(r"[ \t]+", " ", line).strip()
        normalized_lines.append(cleaned)

    joined = "\n".join(normalized_lines).strip()
    return re.sub(r"\n{3,}", "\n\n", joined)


def _strip_bullet_prefix(line: str) -> str:
    return re.sub(r"^[\-\*\u2022\u2023\u25e6\u2043\s]+", "", line).strip()


def _is_any_labeled_line(line: str) -> bool:
    return bool(
        _TITLE_LABEL_RE.match(line)
        or _COMPANY_LABEL_RE.match(line)
        or _EXPERIENCE_LABEL_RE.match(line)
        or _EDUCATION_LABEL_RE.match(line)
        or _DOMAIN_LABEL_RE.match(line)
        or _REQUIRED_SKILLS_INLINE_RE.match(line)
        or _PREFERRED_SKILLS_INLINE_RE.match(line)
        or re.match(r"^(?:location|salary|compensation|employment\s*type|job\s*type|email|phone|website)\s*[:\-–—]", line, re.IGNORECASE)
    )


def _looks_like_company(candidate: str) -> bool:
    clean = candidate.strip()
    if not clean or len(clean) < 2 or len(clean) > 80:
        return False
    lower = clean.lower()
    if lower in _LOCATION_OR_TYPE_WORDS:
        return False
    if "@" in clean or "http" in lower or "www." in lower:
        return False
    return True


def _extract_title_and_company(lines: List[str]) -> Tuple[str, str]:
    title = ""
    company = ""

    # Pass 1: Explicit labels anywhere in the document
    for line in lines:
        if not title:
            m_title = _TITLE_LABEL_RE.match(line)
            if m_title:
                candidate_title = m_title.group(1).strip(" -–—|")
                if 2 <= len(candidate_title) <= 120:
                    title = candidate_title
                    continue
        if not company:
            m_company = _COMPANY_LABEL_RE.match(line)
            if m_company:
                candidate_company = m_company.group(1).strip(" -–—|")
                if _looks_like_company(candidate_company):
                    company = candidate_company
                    continue

    # Pass 2: Header line heuristics from top 5 lines
    for line in lines[:5]:
        if title and company:
            break
        if _is_any_labeled_line(line):
            continue
        if _OTHER_SECTION_RE.match(line) or _REQUIRED_SECTION_RE.match(line) or _PREFERRED_SECTION_RE.match(line):
            continue
        if "@" in line or "http" in line.lower() or "www." in line.lower():
            continue
        if line.endswith(".") or len(line) > 100:
            continue

        # Pattern: "<Title> at <Company>"
        m_at = re.match(r"^(.{3,70}?)\s+at\s+([A-Z][A-Za-z0-9&.,'\-\s]{1,60})$", line)
        if m_at:
            left, right = m_at.group(1).strip(), m_at.group(2).strip()
            if not title and any(k in left.lower().split() for k in _ROLE_KEYWORDS):
                title = left
            if not company and _looks_like_company(right):
                company = right
            continue

        # Pattern: "<Title> | <Company>" or "<Title> — <Company>" or "<Title> - <Company>"
        m_sep = re.split(r"\s+[|\u2014\u2013\-]\s+", line, maxsplit=1)
        if len(m_sep) == 2:
            left, right = m_sep[0].strip(), m_sep[1].strip()
            left_has_role = any(k in re.findall(r"[a-z]+", left.lower()) for k in _ROLE_KEYWORDS)
            if left_has_role:
                if not title and 2 <= len(left) <= 100:
                    title = left
                if not company and _looks_like_company(right) and "," not in right:
                    company = right
                continue

        # Single top line that clearly names a role
        if not title:
            words = re.findall(r"[a-z]+", line.lower())
            if 1 <= len(line.split()) <= 8 and any(w in _ROLE_KEYWORDS for w in words):
                title = line

    return title[:150], company[:150]


def _extract_experience(lines: List[str], full_text: str) -> str:
    for line in lines:
        m = _EXPERIENCE_LABEL_RE.match(line)
        if m:
            val = re.sub(r"\s+", " ", m.group(1)).strip(" .;,-")
            if val and len(val) <= 50:
                return val
            if val:
                # Try extracting concise range/duration from verbose labeled text
                for pat in (_EXP_RANGE_RE, _EXP_PLUS_RE, _EXP_MIN_RE, _EXP_OF_RE):
                    sub = pat.search(val)
                    if sub:
                        return re.sub(r"\s+", " ", sub.group(1)).strip()[:50]

    for pat in (_EXP_RANGE_RE, _EXP_PLUS_RE, _EXP_MIN_RE, _EXP_OF_RE):
        m = pat.search(full_text)
        if m:
            result = re.sub(r"\s+", " ", m.group(1)).strip()
            if pat is _EXP_MIN_RE and "+" not in result:
                result = f"Minimum {result}"
            return result[:50]

    return ""


def _extract_education(lines: List[str], full_text: str) -> str:
    for line in lines:
        m = _EDUCATION_LABEL_RE.match(line)
        if m:
            val = re.sub(r"\s+", " ", m.group(1)).strip(" .;,-")
            if val and any(deg_re.search(val) for deg_re in _DEGREE_REGEXES):
                return val[:100]

    found_degrees: List[str] = []
    seen_lower = set()
    for deg_re in _DEGREE_REGEXES:
        for match in deg_re.finditer(full_text):
            deg = re.sub(r"\s+", " ", match.group(0)).strip(" .,;")
            deg_key = deg.lower()
            if deg and deg_key not in seen_lower:
                # Avoid duplicating short Bachelor/Master match if a specific degree phrase already covers it
                if deg_key in {"bachelor", "bachelor's", "master", "master's"} and any(
                    deg_key in existing for existing in seen_lower
                ):
                    continue
                seen_lower.add(deg_key)
                found_degrees.append(deg)

    if found_degrees:
        joined = " / ".join(found_degrees)
        return joined[:100]

    return ""


def _extract_domain(lines: List[str], full_text: str) -> str:
    for line in lines:
        m = _DOMAIN_LABEL_RE.match(line)
        if m:
            val = re.sub(r"\s+", " ", m.group(1)).strip(" .;,-")
            if val:
                return val[:100]

    lower_text = full_text.lower()
    for domain_name in _KNOWN_DOMAINS:
        if re.search(r"\b" + re.escape(domain_name.lower()) + r"\b", lower_text):
            return domain_name[:100]

    return ""


def _extract_list_skills(raw_segment: str) -> List[str]:
    """
    Extract normalized skills from an explicit comma/semicolon-separated skill list
    using the master vocabulary first, while preserving short custom tech items.
    """
    skills = list(extract_skills_from_text(raw_segment))
    seen = {s.lower() for s in skills}

    # Also check comma/semicolon-separated tokens for explicit technical items not yet in SKILL_VOCABULARY
    for part in re.split(r"[,;/]", raw_segment):
        token = part.strip(" .•-\t")
        if not token or len(token) > 35 or len(token.split()) > 3:
            continue
        # Skip generic filler phrases
        if token.lower() in {"etc", "and", "or", "skills", "experience", "knowledge", "strong", "good"}:
            continue
        if re.search(r"\b(?:years?|yrs?|experience|required|preferred|ability|understanding|knowledge|with|in|of|and|or)\b", token, re.IGNORECASE):
            continue
        normalized = normalize_skill(token)
        if normalized.lower() not in seen:
            seen.add(normalized.lower())
            skills.append(normalized)

    return sorted(skills)


def _extract_required_and_preferred_skills(lines: List[str]) -> Tuple[List[str], List[str]]:
    required_set = set()
    preferred_set = set()

    current_section: str = "general"  # "required" | "preferred" | "general"
    general_lines: List[str] = []

    for raw_line in lines:
        line = _strip_bullet_prefix(raw_line)
        if not line:
            continue

        m_req_inline = _REQUIRED_SKILLS_INLINE_RE.match(line)
        if m_req_inline:
            for s in _extract_list_skills(m_req_inline.group(1)):
                required_set.add(s)
            continue

        m_pref_inline = _PREFERRED_SKILLS_INLINE_RE.match(line)
        if m_pref_inline:
            for s in _extract_list_skills(m_pref_inline.group(1)):
                preferred_set.add(s)
            continue

        if _PREFERRED_SECTION_RE.match(line):
            current_section = "preferred"
            continue
        if _REQUIRED_SECTION_RE.match(line):
            current_section = "required"
            continue
        if _OTHER_SECTION_RE.match(line):
            current_section = "general"
            continue

        line_skills = extract_skills_from_text(line)
        if current_section == "preferred" or _PREFERRED_CUE_RE.search(line):
            for s in line_skills:
                preferred_set.add(s)
        elif current_section == "required":
            for s in line_skills:
                required_set.add(s)
        else:
            general_lines.append(line)

    # Fallback: if no dedicated Required section/inline skills were found, extract from non-preferred job text
    if not required_set and general_lines:
        for s in extract_skills_from_text("\n".join(general_lines)):
            required_set.add(s)

    # Ensure required and preferred sets do not overlap (required takes precedence)
    preferred_set -= required_set

    return sorted(required_set), sorted(preferred_set)


def extract_job_description_from_pdf(file_content: bytes, filename: str) -> str:
    """
    Extract and normalize plain text from an uploaded PDF job description.
    Reuses the shared PyMuPDF parser (parse_pdf) without storing files on disk.
    """
    if not file_content:
        raise ResumeParsingError("Uploaded PDF file is empty (0 bytes).")

    raw_text = parse_pdf(file_content)
    normalized_text = normalize_job_description_text(raw_text)
    if not normalized_text:
        raise ResumeParsingError("Extracted job description text is empty after normalization.")

    return normalized_text


def extract_job_details_from_pdf(file_content: bytes, filename: str) -> Dict[str, Any]:
    """
    Extract complete job description text and structured job fields from a PDF
    using deterministic rule-based NLP and skill vocabulary normalization.
    Returns empty strings/lists for any field that cannot be identified confidently.
    """
    description = extract_job_description_from_pdf(file_content, filename)
    lines = [line.strip() for line in description.split("\n") if line.strip()]

    title, company = _extract_title_and_company(lines)
    experience_required = _extract_experience(lines, description)
    education_required = _extract_education(lines, description)
    domain = _extract_domain(lines, description)
    required_skills, preferred_skills = _extract_required_and_preferred_skills(lines)

    missing_fields: List[str] = []
    if not title:
        missing_fields.append("title")
    if not company:
        missing_fields.append("company")
    if not experience_required:
        missing_fields.append("experience_required")
    if not education_required:
        missing_fields.append("education_required")
    if not domain:
        missing_fields.append("domain")
    if not required_skills:
        missing_fields.append("required_skills")
    if not preferred_skills:
        missing_fields.append("preferred_skills")

    return {
        "extracted_text": description,
        "description": description,
        "filename": filename,
        "character_count": len(description),
        "title": title,
        "company": company,
        "experience_required": experience_required,
        "education_required": education_required,
        "domain": domain,
        "required_skills": required_skills,
        "preferred_skills": preferred_skills,
        "missing_fields": missing_fields,
    }
