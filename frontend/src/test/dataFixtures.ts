import type { DataSummary } from "../types/api";

export function dataSummary(overrides: Partial<DataSummary> = {}): DataSummary {
  return {
    data_folder: "/home/alex/careerpilot/backend/data",
    resumes: 1,
    has_profile: true,
    jobs: 40,
    jobs_untracked: 31,
    tailored_resumes: 2,
    cover_letters: 1,
    applications: 3,
    uploads: { files: 1, bytes: 182_000 },
    generated: { files: 2, bytes: 48_000 },
    database_bytes: 1_200_000,
    ...overrides,
  };
}
