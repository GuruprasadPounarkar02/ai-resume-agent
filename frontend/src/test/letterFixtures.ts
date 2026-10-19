import type { CoverLetterDetail } from "../types/api";

export function coverLetter(overrides: Partial<CoverLetterDetail> = {}): CoverLetterDetail {
  return {
    id: 4,
    job_id: 1,
    job_title: "Graduate Python Developer",
    company: "Harbour Analytics",
    version: 1,
    status: "draft",
    method: "ai",
    model: "llama3.2:3b",
    resume_version_id: null,
    word_count: 62,
    created_at: "2026-10-18T10:00:00Z",
    updated_at: "2026-10-18T10:00:00Z",
    approved_at: null,
    greeting: "Dear Hiring Manager,",
    body:
      "I am applying for the Graduate Python Developer role at Harbour Analytics.\n\n" +
      "During my internship at Northwind Analytics I built REST services in Python and FastAPI.",
    closing: "Kind regards,",
    signature: "Alex Morgan",
    contact: ["Swansea, UK", "alex.morgan@example.com"],
    issues: [{ sentence: "", kind: "style", message: "Quite short (28 words). Most cover letters are 250–400 words." }],
    removed: [
      {
        sentence: "I have deployed services on Kubernetes clusters.",
        reasons: ["Says you have Kubernetes, which isn’t in your resume."],
      },
    ],
    coverage: { mentioned: ["Python", "FastAPI"], not_mentioned: ["Docker"] },
    edited: false,
    generation_note: "",
    employer_note: "Details about the employer come only from the job listing.",
    ...overrides,
  };
}
