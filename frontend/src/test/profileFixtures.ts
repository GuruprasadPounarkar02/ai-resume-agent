import type { Profile, ProfileData, ResumeDetail, ResumeSummary, Skill } from "../types/api";

export const resumeSummary = (overrides: Partial<ResumeSummary> = {}): ResumeSummary => ({
  id: 1,
  original_filename: "Alex Morgan CV.pdf",
  file_type: "pdf",
  size_bytes: 48_000,
  page_count: 1,
  text_length: 844,
  parse_status: "not_started",
  parse_error: null,
  parsed_model: null,
  parsed_at: null,
  is_master: true,
  created_at: "2026-10-18T10:00:00Z",
  ...overrides,
});

const evidence = { verified: true, evidence: "line", source_section: "Skills", warnings: [] as string[] };

export const skill = (name: string, overrides: Partial<Skill> = {}): Skill => ({
  name,
  category: "programming_language",
  user_confirmed: false,
  origin: "resume",
  found_in_sections: ["Skills"],
  ...evidence,
  ...overrides,
});

export const profileData = (overrides: Partial<ProfileData> = {}): ProfileData => ({
  full_name: "Alex Morgan",
  headline: "Graduate software engineer",
  summary: "",
  contact: {
    email: "alex.morgan@example.com",
    phone: "",
    location: "Swansea",
    linkedin: "",
    github: "",
    website: "",
  },
  skills: [
    skill("Python"),
    skill("Kubernetes", {
      category: "cloud_devops",
      verified: false,
      evidence: null,
      source_section: null,
      found_in_sections: [],
      warnings: ["Not found in the resume text"],
    }),
  ],
  education: [],
  experience: [
    {
      employer: "Northwind Analytics",
      job_title: "AI Engineering Intern",
      location: "",
      start_date: "Jun 2024",
      end_date: "Sep 2024",
      technologies: ["Python", "FastAPI"],
      highlights: ["Built a FastAPI service."],
      verified: true,
      evidence: "AI Engineering Intern, Northwind Analytics (Jun 2024 - Sep 2024)",
      source_section: "Experience",
      warnings: [],
    },
  ],
  projects: [],
  certifications: [],
  achievements: [],
  languages: [],
  ...overrides,
});

export const profile = (overrides: Partial<Profile> = {}): Profile => ({
  exists: true,
  status: "draft",
  source_resume_id: 1,
  source_resume_filename: "Alex Morgan CV.pdf",
  data: profileData(),
  updated_at: "2026-10-18T10:05:00Z",
  unverified_skill_count: 1,
  ...overrides,
});

export const noProfile = (): Profile => ({
  exists: false,
  status: "none",
  source_resume_id: null,
  source_resume_filename: null,
  data: profileData({ full_name: "", skills: [], experience: [] }),
  updated_at: null,
  unverified_skill_count: 0,
});

export const resumeDetail = (overrides: Partial<ResumeDetail> = {}): ResumeDetail => ({
  ...resumeSummary(),
  extracted_text: "Alex Morgan\nSKILLS\nPython",
  parsed_profile: null,
  ...overrides,
});

export const settingsResponse = {
  ollama: { base_url: "http://localhost:11434", model: "qwen", timeout_seconds: 120, note: "" },
  job_preferences: {
    countries: [],
    role_levels: [],
    role_categories: [],
    keywords: [],
    work_modes: [],
    min_match_score: 50,
  },
  match_weights: { skills: 40, experience: 30, role_fit: 20, location: 10 },
  max_upload_size_mb: 10,
  environment: "development",
};
