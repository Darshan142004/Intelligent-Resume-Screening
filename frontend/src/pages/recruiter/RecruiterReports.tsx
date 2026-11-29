import React, { useEffect, useState } from 'react';
import {
  FileSpreadsheet,
  Download,
  FileText,
  Loader2,
  AlertCircle,
  CheckCircle2,
  Filter,
  Check
} from 'lucide-react';
import { api } from '../../services/api';

interface JobOption {
  id: number;
  title: string;
  company: string;
}

export const RecruiterReports: React.FC = () => {
  const [jobs, setJobs] = useState<JobOption[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string>('');
  const [loadingJobs, setLoadingJobs] = useState<boolean>(true);
  const [downloadingType, setDownloadingType] = useState<'csv' | 'pdf' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    const fetchJobs = async () => {
      try {
        setLoadingJobs(true);
        const res = await api.get('/jobs');
        if (Array.isArray(res.data)) {
          setJobs(res.data);
        }
      } catch (err) {
        console.error('Failed to load job list for report filtering:', err);
      } finally {
        setLoadingJobs(false);
      }
    };
    fetchJobs();
  }, []);

  const handleDownload = async (type: 'csv' | 'pdf') => {
    try {
      setDownloadingType(type);
      setError(null);
      setSuccess(null);

      const endpoint =
        type === 'csv'
          ? '/reports/candidate-screening-summary'
          : '/reports/aggregate-skill-gap';

      const params = selectedJobId ? { job_id: parseInt(selectedJobId, 10) } : {};

      const response = await api.get(endpoint, {
        params,
        responseType: 'blob'
      });

      // Construct fallback filename based on current timestamp and selected scope
      const timestamp = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
      let filename =
        type === 'csv'
          ? `candidate_screening_summary_${selectedJobId ? `job_${selectedJobId}_` : 'all_'}${timestamp}.csv`
          : `aggregate_skill_gap_analytics_${selectedJobId ? `job_${selectedJobId}_` : 'all_'}${timestamp}.pdf`;

      // Extract filename from Content-Disposition header if provided by backend
      const disposition = response.headers['content-disposition'];
      if (disposition && disposition.includes('filename=')) {
        const match = disposition.match(/filename="?([^";]+)"?/);
        if (match && match[1]) {
          filename = match[1].trim();
        }
      }

      // Create blob and trigger browser download
      const mimeType = type === 'csv' ? 'text/csv;charset=utf-8;' : 'application/pdf';
      const blob = new Blob([response.data], { type: mimeType });
      const downloadUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = downloadUrl;
      link.setAttribute('download', filename);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(downloadUrl);

      setSuccess(
        `${type === 'csv' ? 'Candidate Screening Summary (CSV)' : 'Aggregate Skill Gap Analytics (PDF)'} downloaded successfully.`
      );
    } catch (err: any) {
      console.error(`Failed to export ${type.toUpperCase()} report:`, err);
      let message = `Failed to generate ${type.toUpperCase()} report. Please ensure matching records exist.`;

      if (err.response?.data instanceof Blob) {
        try {
          const text = await err.response.data.text();
          const json = JSON.parse(text);
          if (json.detail) {
            message = json.detail;
          }
        } catch {
          // If body is not JSON, leave default message
        }
      } else if (err.response?.data?.detail) {
        message = err.response.data.detail;
      }
      setError(message);
    } finally {
      setDownloadingType(null);
    }
  };

  const selectedJobTitle = jobs.find((j) => j.id.toString() === selectedJobId)?.title;

  return (
    <div className="space-y-5">
      {/* Page Header */}
      <div className="border-b border-line pb-3">
        <h2 className="text-base font-bold text-text-main">Screening &amp; Analytics Reports</h2>
        <p className="text-xs text-text-muted mt-0.5">
          Generate structured screening summary spreadsheets and macro talent pool skill deficiency reports
        </p>
      </div>

      {/* Scope Filter Bar */}
      <div className="bg-surface border border-line rounded-lg p-3.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-accent shrink-0" />
          <div>
            <span className="text-xs font-semibold text-text-main">Target Scope:</span>
            <span className="text-xs text-text-muted ml-1.5">
              {selectedJobId ? `${selectedJobTitle}` : 'All Positions (Full Talent Pool)'}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <label htmlFor="job-filter" className="text-xs text-text-muted shrink-0">
            Filter by Position:
          </label>
          <select
            id="job-filter"
            value={selectedJobId}
            onChange={(e) => {
              setSelectedJobId(e.target.value);
              setError(null);
              setSuccess(null);
            }}
            disabled={loadingJobs}
            className="text-xs bg-app border border-line rounded px-2.5 py-1.5 text-text-main focus:outline-none focus:border-accent"
          >
            <option value="">All Positions (Full Talent Pool)</option>
            {jobs.map((job) => (
              <option key={job.id} value={job.id}>
                {job.title} — {job.company}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Status Messages */}
      {error && (
        <div className="p-3 bg-red-50 border border-red-200 text-red-700 rounded-md text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-red-600" />
            <span>{error}</span>
          </div>
          <button
            onClick={() => setError(null)}
            className="text-red-500 hover:text-red-700 font-bold ml-2"
          >
            &times;
          </button>
        </div>
      )}

      {success && (
        <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 rounded-md text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
            <span>{success}</span>
          </div>
          <button
            onClick={() => setSuccess(null)}
            className="text-emerald-600 hover:text-emerald-800 font-bold ml-2"
          >
            &times;
          </button>
        </div>
      )}

      {/* Two Report Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Card 1: Candidate Screening Summary CSV */}
        <div className="border border-line rounded-lg p-4 bg-surface space-y-3 flex flex-col justify-between">
          <div className="space-y-2.5">
            <div className="flex items-center space-x-2.5">
              <span className="w-8 h-8 rounded bg-accent-light text-accent flex items-center justify-center shrink-0">
                <FileSpreadsheet className="w-4 h-4" />
              </span>
              <div>
                <h3 className="font-bold text-text-main text-xs sm:text-sm">
                  Candidate Screening Summary Report
                </h3>
                <span className="text-[10px] text-text-muted font-mono uppercase">
                  Format: CSV (Excel Compatible, UTF-8 BOM)
                </span>
              </div>
            </div>

            <p className="text-xs text-text-muted leading-relaxed">
              Export applicant screening evaluations with composite hybrid scores, semantic proximity,
              lexical TF-IDF baseline, skill overlap ratios, and itemized lists of matched and missing
              required and preferred competencies.
            </p>

            <div className="pt-1 flex flex-wrap gap-1.5 text-[10px] text-text-muted">
              <span className="inline-flex items-center gap-1 bg-app px-2 py-0.5 rounded border border-line">
                <Check className="w-3 h-3 text-emerald-600" /> Hybrid &amp; Component Scores
              </span>
              <span className="inline-flex items-center gap-1 bg-app px-2 py-0.5 rounded border border-line">
                <Check className="w-3 h-3 text-emerald-600" /> Matched &amp; Missing Skills
              </span>
              <span className="inline-flex items-center gap-1 bg-app px-2 py-0.5 rounded border border-line">
                <Check className="w-3 h-3 text-emerald-600" /> Excel Ready
              </span>
            </div>
          </div>

          <div className="pt-2 border-t border-line/60 flex items-center justify-between">
            <span className="text-[11px] text-text-muted">
              {selectedJobId ? `Scope: Job #${selectedJobId}` : 'Scope: All evaluated jobs'}
            </span>
            <button
              onClick={() => handleDownload('csv')}
              disabled={downloadingType !== null}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-accent hover:bg-[#254665] text-white text-xs font-semibold rounded transition shadow-sm disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {downloadingType === 'csv' ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Generating CSV...</span>
                </>
              ) : (
                <>
                  <Download className="w-3.5 h-3.5" />
                  <span>Export CSV</span>
                </>
              )}
            </button>
          </div>
        </div>

        {/* Card 2: Aggregate Skill Gap Analytics PDF */}
        <div className="border border-line rounded-lg p-4 bg-surface space-y-3 flex flex-col justify-between">
          <div className="space-y-2.5">
            <div className="flex items-center space-x-2.5">
              <span className="w-8 h-8 rounded bg-accent-light text-accent flex items-center justify-center shrink-0">
                <FileText className="w-4 h-4" />
              </span>
              <div>
                <h3 className="font-bold text-text-main text-xs sm:text-sm">
                  Aggregate Skill Gap Analytics
                </h3>
                <span className="text-[10px] text-text-muted font-mono uppercase">
                  Format: PDF (A4 Document, Multi-Page)
                </span>
              </div>
            </div>

            <p className="text-xs text-text-muted leading-relaxed">
              Macro-level diagnostic report identifying critical technical deficiencies and prevalent
              competencies across the applicant pool. Features executive talent pool KPIs, top missing
              required skill frequencies, and position-by-position alignment metrics.
            </p>

            <div className="pt-1 flex flex-wrap gap-1.5 text-[10px] text-text-muted">
              <span className="inline-flex items-center gap-1 bg-app px-2 py-0.5 rounded border border-line">
                <Check className="w-3 h-3 text-accent" /> Executive Talent Pool KPIs
              </span>
              <span className="inline-flex items-center gap-1 bg-app px-2 py-0.5 rounded border border-line">
                <Check className="w-3 h-3 text-accent" /> Top Skill Deficiencies
              </span>
              <span className="inline-flex items-center gap-1 bg-app px-2 py-0.5 rounded border border-line">
                <Check className="w-3 h-3 text-accent" /> Position Alignment Matrix
              </span>
            </div>
          </div>

          <div className="pt-2 border-t border-line/60 flex items-center justify-between">
            <span className="text-[11px] text-text-muted">
              {selectedJobId ? `Scope: Job #${selectedJobId}` : 'Scope: All evaluated jobs'}
            </span>
            <button
              onClick={() => handleDownload('pdf')}
              disabled={downloadingType !== null}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-accent hover:bg-[#254665] text-white text-xs font-semibold rounded transition shadow-sm disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {downloadingType === 'pdf' ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Generating PDF...</span>
                </>
              ) : (
                <>
                  <Download className="w-3.5 h-3.5" />
                  <span>Export PDF</span>
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
