export interface CategoryScore {
  name: string;
  score: number;
  rationale: string;
}

export interface ExperienceItem {
  title: string;
  company: string;
  duration: string;
}

export interface EducationItem {
  degree: string;
  institution: string;
  year: string;
}

export interface Job {
  job_id: string;
  owner_id: string;
  title: string;
  description: string;
  created_at: string;
  updated_at: string;
}

export interface JobInput {
  title: string;
  description: string;
}

export interface Candidate {
  job_id: string;
  candidate_id: string;
  file_name: string;
  s3_key: string;
  status: string;
  created_at: string;
  candidate_name: string | null;
  candidate_email: string | null;
  overall_score: number;
  categories: CategoryScore[];
  skills: string[];
  experience: ExperienceItem[];
  education: EducationItem[];
  suggestions: string[];
}

export interface JobUploadItem {
  file_name: string;
  upload_url: string;
  upload_fields: Record<string, string>;
  s3_key: string;
  expires_in: number;
}

export interface UserDataCounts {
  files: number;
  candidates: number;
  jobs: number;
}

export interface JobsReassigned {
  jobs: number;
}
