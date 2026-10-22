import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useDocumentTitle } from "./useDocumentTitle";
import { useUnsavedChanges } from "./useUnsavedChanges";

function Editor({ dirty, title }: { dirty: boolean; title?: string }) {
  useUnsavedChanges(dirty);
  useDocumentTitle(title);
  return null;
}

const leave = () => {
  const event = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(event);
  return event.defaultPrevented;
};

describe("hooks", () => {
  it("warns before leaving only while there are unsaved edits", () => {
    const { rerender, unmount } = render(<Editor dirty={false} />);
    expect(leave()).toBe(false);
    rerender(<Editor dirty />);
    expect(leave()).toBe(true);
    rerender(<Editor dirty={false} />);
    expect(leave()).toBe(false);
    rerender(<Editor dirty />);
    unmount();
    expect(leave()).toBe(false);
  });

  it("sets the tab title", () => {
    const { rerender } = render(<Editor dirty={false} title="Jobs" />);
    expect(document.title).toBe("Jobs · CareerPilot");
    rerender(<Editor dirty={false} />);
    expect(document.title).toBe("CareerPilot");
  });
});
