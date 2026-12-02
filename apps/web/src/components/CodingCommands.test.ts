import { describe, expect, it } from "vitest";
import { matchingCommands, typedTrigger, withoutTrigger } from "./CodingCommands";

describe("Code's / commands", () => {
  it("reads what's typed at the cursor: / for a command, @ for an issue", () => {
    expect(typedTrigger("/")).toEqual({ kind: "command", query: "" });
    expect(typedTrigger("fix the login /tri")).toEqual({ kind: "command", query: "tri" });
    expect(typedTrigger("@KUN-4")).toEqual({ kind: "issue", query: "KUN-4" });
    expect(typedTrigger("a/b path")).toBeNull();
    expect(typedTrigger("see src/app")).toBeNull();
  });

  it("offers the workers and /issue, leaving out those that run commands in a Plan turn", () => {
    expect(matchingCommands("").map((c) => c.cmd)).toEqual(["explore", "test", "triage", "review", "issue"]);
    expect(matchingCommands("t").map((c) => c.cmd)).toEqual(["test", "triage"]);
    expect(matchingCommands("", { noCommands: true }).map((c) => c.cmd)).toEqual(["explore", "review", "issue"]);
    expect(matchingCommands("", { issues: false }).map((c) => c.cmd)).not.toContain("issue");
  });

  it("drops the command once it's picked", () => {
    expect(withoutTrigger("why does it fail /tri")).toBe("why does it fail");
    expect(withoutTrigger("/explore")).toBe("");
  });

  it("matches enabled skills via /<skill-id> alongside built-in commands", () => {
    const skills = [
      { id: "security-review", name: "Security Review", description: "OWASP checklist" },
      { id: "backend-fastapi-service-patterns", name: "FastAPI Patterns", description: "FastAPI rules" },
    ];
    expect(matchingCommands("sec", { skills }).map((c) => c.cmd)).toEqual(["security-review"]);
    expect(matchingCommands("fast", { skills }).map((c) => c.skillId)).toEqual(["backend-fastapi-service-patterns"]);
  });
});
