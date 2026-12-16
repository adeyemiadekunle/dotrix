import assert from "node:assert/strict";
import test from "node:test";

import { webUrl } from "./config";

test("webUrl prefers KUNL_WEB_URL over DOTRIX_WEB_URL and falls back to DOTRIX_WEB_URL", () => {
  const prevKunl = process.env.KUNL_WEB_URL;
  const prevDotrix = process.env.DOTRIX_WEB_URL;
  try {
    process.env.KUNL_WEB_URL = "https://app.kunl.cc";
    process.env.DOTRIX_WEB_URL = "https://app.dotrix.cc";
    assert.equal(webUrl(), "https://app.kunl.cc");

    delete process.env.KUNL_WEB_URL;
    assert.equal(webUrl(), "https://app.dotrix.cc");
  } finally {
    if (prevKunl === undefined) delete process.env.KUNL_WEB_URL;
    else process.env.KUNL_WEB_URL = prevKunl;
    if (prevDotrix === undefined) delete process.env.DOTRIX_WEB_URL;
    else process.env.DOTRIX_WEB_URL = prevDotrix;
  }
});
