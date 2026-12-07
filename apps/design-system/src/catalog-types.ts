import type { ReactNode } from "react";

export interface ComponentDoc {
  id: string;
  section: "components" | "ai" | "workspace";
  name: string;
  importPath: string;
  summary: string;
  column?: boolean;
  code: string;
  render: () => ReactNode;
  notes?: string[];
  extra?: () => ReactNode;
}
