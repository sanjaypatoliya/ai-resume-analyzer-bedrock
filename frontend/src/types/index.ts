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
