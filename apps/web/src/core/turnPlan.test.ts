import { describe, expect, it } from "vitest";
import { extractTurnPlan, turnPlanProgress } from "./turnPlan";

describe("extractTurnPlan", () => {
  it("returns the latest valid plan event from a turn's stream", () => {
    const events = [
      { kind: "step", text: "Started" },
      {
        kind: "plan",
        text: JSON.stringify([
          { title: "Read code", status: "in_progress" },
          { title: "Run tests", status: "pending" },
        ]),
      },
      { kind: "tool", text: "Read app.py" },
      {
        kind: "plan",
        text: JSON.stringify([
          { title: "Read code", status: "completed" },
          { title: "Run tests", status: "in_progress" },
        ]),
      },
    ];
    const items = extractTurnPlan(events);
    expect(items).toEqual([
      { title: "Read code", status: "completed" },
      { title: "Run tests", status: "in_progress" },
    ]);
    expect(turnPlanProgress(items)).toEqual({
      completed: 1,
      active: { title: "Run tests", status: "in_progress" },
      total: 2,
    });
  });

  it("ignores malformed plan JSON and falls back to the previous valid plan", () => {
    const events = [
      { kind: "plan", text: JSON.stringify([{ title: "Step 1", status: "completed" }]) },
      { kind: "plan", text: "{not valid json" },
    ];
    expect(extractTurnPlan(events)).toEqual([{ title: "Step 1", status: "completed" }]);
  });

  it("returns an empty array when no plan event exists", () => {
    expect(extractTurnPlan([{ kind: "tool", text: "Ran pytest" }])).toEqual([]);
  });
});
