import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { job } from "../test/jobFixtures";
import { JobCard } from "./JobCard";

const copy = (id: number, source: string, source_name: string, location: string) => ({
  id,
  source,
  source_name,
  source_url: `https://example.com/jobs/${id}`,
  location,
});

describe("JobCard", () => {
  it("says when the same advert is posted for other towns, separately from other sites", () => {
    render(
      <MemoryRouter>
        <JobCard
          job={job({
            source: "reed",
            also_listed_on: [
              copy(2, "reed", "Reed.co.uk", "IG117LU, United Kingdom"),
              copy(3, "reed", "Reed.co.uk", "HG13DZ, United Kingdom"),
              copy(4, "adzuna", "Adzuna", "London"),
            ],
          })}
          onState={vi.fn()}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText(/also on Adzuna/)).toBeInTheDocument();
    expect(screen.queryByText(/also on Reed/)).not.toBeInTheDocument();
    expect(screen.getByText(/same advert in 2 other locations/)).toBeInTheDocument();
  });
});
