import React, { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../../services/api';
import {
  PlusCircle,
  ArrowLeft,
  CheckCircle2,
  AlertTriangle,
  FileUp,
  FileText,
  Loader2,
  X,
  RefreshCw,
} from 'lucide-react';

const MAX_JOB_PDF_BYTES = 10 * 1024 * 1024; // 10 MB

type DescriptionInputMode = 'manual' | 'pdf';

interface ExtractDescriptionResponse {
  extracted_text: string;
  description: string;
  filename: string;
  character_count: number;
  title: string;
  company: string;
  experience_required: string;
  education_required: string;
  domain: string;
  required_skills: string[];
  preferred_skills: string[];
  missing_fields: string[];
}

const FIELD_LABELS: Record<string, string> = {
  title: 'Job Title',
  company: 'Company / Hiring Entity',
  experience_required: 'Experience Required',
  education_required: 'Education Required',
  domain: 'Domain',
  required_skills: 'Required Technical Skills',
  preferred_skills: 'Preferred Technical Skills',
};

const formatFileSize = (bytes: number): string => {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
};

export const CreateJob: React.FC = () => {
  const navigate = useNavigate();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [formData, setFormData] = useState({
    title: '',
    company: '',
    description: '',
    experience_required: '',
    education_required: '',
    domain: '',
    required_skills: '',
    preferred_skills: '',
  });

  const [descriptionMode, setDescriptionMode] = useState<DescriptionInputMode>('manual');
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [notDetectedFields, setNotDetectedFields] = useState<Set<string>>(new Set());
  const [extractionFeedback, setExtractionFeedback] = useState<{
    type: 'success' | 'error';
    message: string;
    missingLabels?: string[];
  } | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
    if (value.trim() && notDetectedFields.has(name)) {
      setNotDetectedFields((prev) => {
        const next = new Set(prev);
        next.delete(name);
        return next;
      });
    }
  };

  const selectPdfFile = (file: File | null) => {
    if (!file) return;

    const isPdfExt = file.name.toLowerCase().endsWith('.pdf');
    if (!isPdfExt) {
      setPdfFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      setExtractionFeedback({
        type: 'error',
        message: 'Unsupported file format. Please upload a PDF (.pdf) file.',
      });
      return;
    }

    if (file.size === 0) {
      setPdfFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      setExtractionFeedback({
        type: 'error',
        message: `File "${file.name}" is empty (0 bytes).`,
      });
      return;
    }

    if (file.size > MAX_JOB_PDF_BYTES) {
      setPdfFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      setExtractionFeedback({
        type: 'error',
        message: `File "${file.name}" exceeds the 10 MB size limit.`,
      });
      return;
    }

    setPdfFile(file);
    setExtractionFeedback(null);
  };

  const handlePdfInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] || null;
    selectPdfFile(file);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    if (extracting || submitting) return;
    const droppedFile = e.dataTransfer.files?.[0] || null;
    selectPdfFile(droppedFile);
  };

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (!extracting && !submitting) {
      setIsDragging(true);
    }
  };

  const handleDragLeave = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
  };

  const handleRemovePdf = () => {
    setPdfFile(null);
    setExtractionFeedback(null);
    setNotDetectedFields(new Set());
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const handleReplacePdf = () => {
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
      fileInputRef.current.click();
    }
  };

  const handleExtractJobDetails = async () => {
    if (!pdfFile || extracting || submitting) return;

    setExtracting(true);
    setExtractionFeedback(null);
    setFeedback(null);

    try {
      const payload = new FormData();
      payload.append('file', pdfFile);

      const res = await api.post<ExtractDescriptionResponse>('/jobs/extract-description', payload, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });

      const data = res.data;
      const extractedDescription = data.description || data.extracted_text || '';
      const reqSkillsText = (data.required_skills || []).join(', ');
      const prefSkillsText = (data.preferred_skills || []).join(', ');

      const nextForm = {
        title: data.title || formData.title,
        company: data.company || formData.company,
        description: extractedDescription,
        experience_required: data.experience_required || formData.experience_required,
        education_required: data.education_required || formData.education_required,
        domain: data.domain || formData.domain,
        required_skills: reqSkillsText || formData.required_skills,
        preferred_skills: prefSkillsText || formData.preferred_skills,
      };
      setFormData(nextForm);

      const stillMissing = (data.missing_fields || []).filter((field) => {
        const val = nextForm[field as keyof typeof nextForm];
        return !val || !val.trim();
      });
      setNotDetectedFields(new Set(stillMissing));

      const missingLabels = stillMissing.map((f) => FIELD_LABELS[f] || f);
      setExtractionFeedback({
        type: 'success',
        message: `Extracted job details from "${data.filename}". Review and edit the fields below before saving.`,
        missingLabels,
      });
    } catch (err: any) {
      console.error(err);
      const detail =
        err.response?.data?.detail ||
        'Failed to extract job details from the uploaded PDF. Please try another file or enter the details manually.';
      setExtractionFeedback({
        type: 'error',
        message: typeof detail === 'string' ? detail : JSON.stringify(detail),
      });
    } finally {
      setExtracting(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || extracting) return;

    setSubmitting(true);
    setFeedback(null);

    try {
      const payload = {
        title: formData.title.trim(),
        company: formData.company.trim(),
        description: formData.description.trim(),
        experience_required: formData.experience_required.trim(),
        education_required: formData.education_required.trim(),
        domain: formData.domain.trim(),
        required_skills: formData.required_skills ? formData.required_skills.split(',').map((s) => s.trim()).filter(Boolean) : [],
        preferred_skills: formData.preferred_skills ? formData.preferred_skills.split(',').map((s) => s.trim()).filter(Boolean) : [],
      };

      await api.post('/jobs', payload);
      setFeedback({ type: 'success', message: 'Job requisition created and saved successfully.' });
      setTimeout(() => navigate('/recruiter/jobs'), 800);
    } catch (err: any) {
      console.error(err);
      const detail = err.response?.data?.detail;
      setFeedback({
        type: 'error',
        message:
          typeof detail === 'string'
            ? detail
            : 'Failed to create job requisition. Please verify input fields.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const renderNotDetectedTag = (fieldName: string) =>
    notDetectedFields.has(fieldName) ? (
      <span className="ml-1.5 text-[10px] font-medium text-amber-700 bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded">
        Not detected in PDF
      </span>
    ) : null;

  return (
    <div className="max-w-3xl space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-b border-line pb-3">
        <div>
          <h2 className="text-base font-bold text-text-main">Create Job Requisition</h2>
          <p className="text-xs text-text-muted mt-0.5">
            Enter job details manually or upload a PDF job description to prefill fields
          </p>
        </div>

        <div className="flex items-center gap-3">
          <div
            role="group"
            aria-label="Job entry method"
            className="inline-flex rounded-md border border-line bg-app p-0.5"
          >
            <button
              type="button"
              onClick={() => setDescriptionMode('manual')}
              className={`px-3 py-1 rounded text-[11px] font-semibold transition ${
                descriptionMode === 'manual'
                  ? 'bg-white text-text-main shadow-xs'
                  : 'text-text-muted hover:text-text-main'
              }`}
            >
              Enter Manually
            </button>
            <button
              type="button"
              onClick={() => setDescriptionMode('pdf')}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded text-[11px] font-semibold transition ${
                descriptionMode === 'pdf'
                  ? 'bg-white text-accent shadow-xs'
                  : 'text-text-muted hover:text-text-main'
              }`}
            >
              <FileUp className="w-3 h-3" />
              <span>Upload PDF</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => navigate('/recruiter/jobs')}
            className="flex items-center gap-1.5 text-xs text-text-muted hover:text-text-main transition px-2 py-1 rounded hover:bg-app"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back to Jobs</span>
          </button>
        </div>
      </div>

      {feedback && (
        <div
          className={`p-3 rounded-md text-xs font-medium border flex items-center gap-2 ${
            feedback.type === 'success'
              ? 'bg-status-success-bg text-status-success border-status-success-border'
              : 'bg-status-danger-bg text-status-danger border-status-danger-border'
          }`}
        >
          {feedback.type === 'success' ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertTriangle className="w-4 h-4 shrink-0" />
          )}
          <span>{feedback.message}</span>
        </div>
      )}

      {/* Optional PDF Upload Card */}
      {descriptionMode === 'pdf' && (
        <div className="bg-app border border-line rounded-lg p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <label className="text-xs font-semibold text-text-main">
              Upload Job Description (PDF)
            </label>
            <span className="text-[11px] text-text-muted">PDF up to 10 MB</span>
          </div>

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handlePdfInputChange}
            className="hidden"
            aria-label="Upload Job Description (PDF)"
          />

          {!pdfFile ? (
            <div
              onDrop={handleDrop}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onClick={() => fileInputRef.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  fileInputRef.current?.click();
                }
              }}
              className={`border border-dashed rounded-md p-5 bg-white text-center cursor-pointer transition ${
                isDragging
                  ? 'border-accent bg-accent-light/40'
                  : 'border-line-strong hover:border-accent'
              }`}
            >
              <FileUp className="w-5 h-5 text-accent mx-auto mb-1.5" />
              <p className="text-xs font-medium text-text-main">
                Drag and drop a PDF here, or <span className="text-accent font-semibold">browse</span>
              </p>
              <p className="text-[11px] text-text-muted mt-0.5">
                Identifiable job fields, skills, and description will populate the form for review
              </p>
            </div>
          ) : (
            <div
              onDrop={handleDrop}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              className={`border rounded-md p-3 bg-white flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 transition ${
                isDragging ? 'border-accent bg-accent-light/30' : 'border-line'
              }`}
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <span className="w-8 h-8 rounded bg-accent-light text-accent flex items-center justify-center shrink-0">
                  <FileText className="w-4 h-4" />
                </span>
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-text-main truncate" title={pdfFile.name}>
                    {pdfFile.name}
                  </p>
                  <p className="text-[11px] text-text-muted">{formatFileSize(pdfFile.size)}</p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={handleReplacePdf}
                  disabled={extracting || submitting}
                  className="inline-flex items-center gap-1 px-2.5 py-1 border border-line rounded text-[11px] font-medium text-text-muted hover:text-text-main hover:bg-app transition disabled:opacity-50"
                >
                  <RefreshCw className="w-3 h-3" />
                  <span>Replace</span>
                </button>
                <button
                  type="button"
                  onClick={handleRemovePdf}
                  disabled={extracting || submitting}
                  className="inline-flex items-center gap-1 px-2.5 py-1 border border-line rounded text-[11px] font-medium text-text-muted hover:text-status-danger hover:bg-status-danger-bg transition disabled:opacity-50"
                >
                  <X className="w-3 h-3" />
                  <span>Remove</span>
                </button>
                <button
                  type="button"
                  onClick={handleExtractJobDetails}
                  disabled={extracting || submitting}
                  className="inline-flex items-center gap-1.5 px-3 py-1 bg-accent hover:bg-accent-hover text-white rounded text-[11px] font-semibold transition disabled:opacity-50"
                >
                  {extracting ? (
                    <>
                      <Loader2 className="w-3 h-3 animate-spin" />
                      <span>Extracting Job Details...</span>
                    </>
                  ) : (
                    <span>Extract Job Details</span>
                  )}
                </button>
              </div>
            </div>
          )}

          {extractionFeedback && (
            <div
              className={`p-2.5 rounded-md text-[11px] font-medium border space-y-1 ${
                extractionFeedback.type === 'success'
                  ? 'bg-status-success-bg text-status-success border-status-success-border'
                  : 'bg-status-danger-bg text-status-danger border-status-danger-border'
              }`}
            >
              <div className="flex items-start gap-2">
                {extractionFeedback.type === 'success' ? (
                  <CheckCircle2 className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                ) : (
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                )}
                <span>{extractionFeedback.message}</span>
              </div>
              {extractionFeedback.missingLabels && extractionFeedback.missingLabels.length > 0 && (
                <p className="pl-5 text-[11px] text-amber-800">
                  Could not detect automatically (enter manually if applicable):{' '}
                  <span className="font-semibold">{extractionFeedback.missingLabels.join(', ')}</span>
                </p>
              )}
            </div>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Row 1: Title & Company */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-text-main mb-1">
              Job Title <span className="text-rose-500">*</span>
              {renderNotDetectedTag('title')}
            </label>
            <input
              type="text"
              name="title"
              required
              value={formData.title}
              onChange={handleChange}
              placeholder="e.g. Senior Full Stack Engineer"
              className="w-full px-3 py-2 border border-line rounded-md text-xs text-text-main bg-white placeholder-text-muted/60 focus:border-accent focus:ring-1 focus:ring-accent outline-none transition"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-text-main mb-1">
              Company / Hiring Entity <span className="text-rose-500">*</span>
              {renderNotDetectedTag('company')}
            </label>
            <input
              type="text"
              name="company"
              required
              value={formData.company}
              onChange={handleChange}
              placeholder="e.g. TechCorp Systems"
              className="w-full px-3 py-2 border border-line rounded-md text-xs text-text-main bg-white placeholder-text-muted/60 focus:border-accent focus:ring-1 focus:ring-accent outline-none transition"
            />
          </div>
        </div>

        {/* Row 2: Experience, Education, Domain */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label className="block text-xs font-semibold text-text-main mb-1">
              Experience Required
              {renderNotDetectedTag('experience_required')}
            </label>
            <input
              type="text"
              name="experience_required"
              value={formData.experience_required}
              onChange={handleChange}
              placeholder="e.g. 3-5 years"
              className="w-full px-3 py-2 border border-line rounded-md text-xs text-text-main bg-white placeholder-text-muted/60 focus:border-accent focus:ring-1 focus:ring-accent outline-none transition"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-text-main mb-1">
              Education Required
              {renderNotDetectedTag('education_required')}
            </label>
            <input
              type="text"
              name="education_required"
              value={formData.education_required}
              onChange={handleChange}
              placeholder="e.g. B.Tech / MCA / M.Tech"
              className="w-full px-3 py-2 border border-line rounded-md text-xs text-text-main bg-white placeholder-text-muted/60 focus:border-accent focus:ring-1 focus:ring-accent outline-none transition"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-text-main mb-1">
              Domain
              {renderNotDetectedTag('domain')}
            </label>
            <input
              type="text"
              name="domain"
              value={formData.domain}
              onChange={handleChange}
              placeholder="e.g. Software Engineering"
              className="w-full px-3 py-2 border border-line rounded-md text-xs text-text-main bg-white placeholder-text-muted/60 focus:border-accent focus:ring-1 focus:ring-accent outline-none transition"
            />
          </div>
        </div>

        {/* Row 3: Job Description */}
        <div>
          <label htmlFor="job-description-textarea" className="block text-xs font-semibold text-text-main mb-1">
            Job Description <span className="text-rose-500">*</span>
          </label>
          <textarea
            id="job-description-textarea"
            name="description"
            rows={6}
            required
            value={formData.description}
            onChange={handleChange}
            placeholder="Comprehensive description of responsibilities, technical tasks, and scope..."
            className="w-full px-3 py-2 border border-line rounded-md text-xs text-text-main bg-white placeholder-text-muted/60 focus:border-accent focus:ring-1 focus:ring-accent outline-none transition"
          />
        </div>

        {/* Row 4: Required & Preferred Skills */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-text-main mb-1">
              Required Technical Skills
              {renderNotDetectedTag('required_skills')}
            </label>
            <p className="text-[10px] text-text-muted mb-1.5">Comma-separated skills (used for strict overlap ratio)</p>
            <input
              type="text"
              name="required_skills"
              value={formData.required_skills}
              onChange={handleChange}
              placeholder="Python, FastAPI, PostgreSQL, Docker"
              className="w-full px-3 py-2 border border-line rounded-md text-xs text-text-main bg-white placeholder-text-muted/60 focus:border-accent focus:ring-1 focus:ring-accent outline-none transition"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-text-main mb-1">
              Preferred Technical Skills
              {renderNotDetectedTag('preferred_skills')}
            </label>
            <p className="text-[10px] text-text-muted mb-1.5">Comma-separated skills (additional scoring bonus)</p>
            <input
              type="text"
              name="preferred_skills"
              value={formData.preferred_skills}
              onChange={handleChange}
              placeholder="PyTorch, Kubernetes, Redis, CI/CD"
              className="w-full px-3 py-2 border border-line rounded-md text-xs text-text-main bg-white placeholder-text-muted/60 focus:border-accent focus:ring-1 focus:ring-accent outline-none transition"
            />
          </div>
        </div>

        {/* Form Actions */}
        <div className="pt-3 border-t border-line flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={() => navigate('/recruiter/jobs')}
            disabled={submitting}
            className="px-3.5 py-1.5 border border-line text-xs font-medium text-text-muted hover:text-text-main hover:bg-app rounded-md transition disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting || extracting}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 bg-accent hover:bg-accent-hover text-white text-xs font-semibold rounded-md shadow-xs transition disabled:opacity-50"
          >
            <PlusCircle className="w-3.5 h-3.5" />
            <span>{submitting ? 'Creating Requisition...' : 'Save Job Requisition'}</span>
          </button>
        </div>
      </form>
    </div>
  );
};
