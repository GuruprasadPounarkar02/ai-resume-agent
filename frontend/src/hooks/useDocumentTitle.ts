import { useEffect } from "react";

/** Sets the browser tab title, e.g. "Applications · CareerPilot". */
export function useDocumentTitle(title: string | null | undefined) {
  useEffect(() => {
    document.title = title ? `${title} · CareerPilot` : "CareerPilot";
  }, [title]);
}
