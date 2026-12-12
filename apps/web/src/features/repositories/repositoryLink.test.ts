import { describe, expect, it } from "vitest";
import { githubRepositoryName, repositoryLinkHint } from "./repositoryLink";

describe("GitHub repository links", () => {
  it("recognizes plain repository links and git clone URLs in chat", () => {
    expect(repositoryLinkHint("Connect [this repo](https://github.com/Ada/docker-smoke-test.git), please.")).toBe("ada/docker-smoke-test");
    expect(repositoryLinkHint("https://github.com/Ada/docker-smoke-test/")).toBe("ada/docker-smoke-test");
    expect(githubRepositoryName("https://github.com/Ada/docker-smoke-test.git")).toBe("Ada/docker-smoke-test");
  });

  it("never interprets lookalike hosts, credentials, file links, or multiple repos as a connection hint", () => {
    for (const link of [
      "https://github.com.example.com/ada/repo",
      "https://github.com@contoso.com/ada/repo",
      "https://someone@github.com/ada/repo",
      "https://github.com/ada/repo/tree/main",
      "https://github.com/ada/%2e%2e",
      "https://github.com/ada/a https://github.com/ada/b",
    ])
      expect(repositoryLinkHint(link)).toBeNull();
  });
});
