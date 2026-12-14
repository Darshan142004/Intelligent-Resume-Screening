import React from 'react';
import { Link } from 'react-router-dom';
import { Briefcase, UserCheck, Check, ArrowRight, LucideIcon } from 'lucide-react';

interface WorkspaceCardConfig {
  title: string;
  description: string;
  highlights: string[];
  ctaLabel: string;
  to: string;
  variant: 'primary' | 'secondary';
  icon: LucideIcon;
}

interface ScoringComponent {
  title: string;
  weight: string;
  description: string;
}

const WORKSPACES: WorkspaceCardConfig[] = [
  {
    title: 'Recruiter Workspace',
    description: 'Manage job openings, screen resumes, and compare candidate matches.',
    highlights: [
      'Create job openings with required skills',
      'Upload individual or bulk resumes',
      'Review candidate rankings and match scores',
      'Identify missing skills',
    ],
    ctaLabel: 'Open Recruiter Workspace',
    to: '/recruiter',
    variant: 'primary',
    icon: Briefcase,
  },
  {
    title: 'Candidate Workspace',
    description: 'Upload your resume, compare it with a job, and understand your skill gaps.',
    highlights: [
      'Upload and review your resume',
      'View extracted profile information',
      'Compare your profile with a selected job',
      'Identify matched and missing skills',
    ],
    ctaLabel: 'Open Candidate Workspace',
    to: '/candidate',
    variant: 'secondary',
    icon: UserCheck,
  },
];

const SCORING_COMPONENTS: ScoringComponent[] = [
  {
    title: 'Keyword Matching',
    weight: '25%',
    description: 'Measures how closely resume wording and role terminology match the job description.',
  },
  {
    title: 'Semantic Similarity',
    weight: '45%',
    description: 'Evaluates overall context and role alignment beyond exact keyword matches.',
  },
  {
    title: 'Skill Overlap',
    weight: '30%',
    description: 'Checks how many required and preferred skills from the job appear in the resume.',
  },
];

export const Home: React.FC = () => {
  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      {/* Hero Section */}
      <section className="bg-surface border border-line rounded-lg px-6 py-6 sm:px-8 sm:py-7 shadow-sm">
        <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-text-main">
          Intelligent Resume Screening and Job Matching System
        </h1>
        <p className="mt-2 text-sm text-text-muted max-w-2xl leading-relaxed">
          Find relevant candidates faster by comparing resumes with job requirements and identifying skill gaps.
        </p>
      </section>

      {/* Workspace Entry Cards */}
      <section className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {WORKSPACES.map((workspace) => {
          const Icon = workspace.icon;
          const isPrimary = workspace.variant === 'primary';

          return (
            <div
              key={workspace.to}
              className="bg-surface rounded-lg border border-line p-6 flex flex-col justify-between shadow-sm hover:border-line-strong hover:shadow transition-all"
            >
              <div>
                <div className="flex items-center gap-3">
                  <div className="w-9 h-9 rounded-md bg-accent-light text-accent flex items-center justify-center shrink-0">
                    <Icon className="w-4 h-4" />
                  </div>
                  <h2 className="text-base font-semibold text-text-main">{workspace.title}</h2>
                </div>

                <p className="mt-3 text-sm text-text-muted leading-relaxed">
                  {workspace.description}
                </p>

                <ul className="mt-5 pt-4 border-t border-line-subtle space-y-2.5 text-xs sm:text-[13px] text-text-main">
                  {workspace.highlights.map((item) => (
                    <li key={item} className="flex items-center gap-2.5">
                      <Check className="w-3.5 h-3.5 text-accent shrink-0" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <Link
                to={workspace.to}
                className={`mt-6 w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 text-xs sm:text-[13px] font-semibold rounded-md transition ${
                  isPrimary
                    ? 'bg-accent hover:bg-accent-hover text-white'
                    : 'bg-surface hover:bg-app text-text-main border border-line hover:border-line-strong'
                }`}
              >
                <span>{workspace.ctaLabel}</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          );
        })}
      </section>

      {/* Hybrid Scoring Methodology */}
      <section className="bg-surface rounded-lg border border-line p-6 shadow-sm">
        <div className="mb-4">
          <h3 className="text-sm font-semibold text-text-main">Hybrid Scoring Methodology</h3>
          <p className="text-xs text-text-muted mt-0.5">
            Match scores combine three weighted dimensions to rank candidates fairly and transparently.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {SCORING_COMPONENTS.map((component) => (
            <div
              key={component.title}
              className="p-4 rounded-md bg-app border border-line-subtle"
            >
              <div className="flex items-center justify-between gap-2 mb-1.5">
                <span className="text-xs sm:text-[13px] font-semibold text-text-main">
                  {component.title}
                </span>
                <span className="font-mono text-[11px] font-semibold text-accent bg-accent-light px-2 py-0.5 rounded">
                  {component.weight}
                </span>
              </div>
              <p className="text-xs text-text-muted leading-relaxed">
                {component.description}
              </p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
