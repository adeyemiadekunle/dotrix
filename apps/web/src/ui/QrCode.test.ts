import { describe, expect, it } from "vitest";

import { encodeQrMatrix } from "./QrCode";

describe("encodeQrMatrix", () => {
  it("encodes Dotrix Web URLs into a valid square QR matrix with 3 finder patterns", () => {
    const matrix = encodeQrMatrix("https://app.dotrix.cc/w/kunemi/codes?project=DOT&session=12345678");
    const size = matrix.length;
    expect(size).toBeGreaterThanOrEqual(21);
    expect((size - 17) % 4).toBe(0);
    for (const row of matrix) expect(row.length).toBe(size);

    // Verify 7x7 finder pattern centers (3x3 dark block) in top-left, top-right, bottom-left.
    const corners: [number, number][] = [
      [0, 0],
      [0, size - 7],
      [size - 7, 0],
    ];
    for (const [top, left] of corners) {
      expect(matrix[top]![left]).toBe(true);
      expect(matrix[top + 1]![left + 1]).toBe(false);
      expect(matrix[top + 3]![left + 3]).toBe(true);
    }
    // Dark module at (size - 8, 8)
    expect(matrix[size - 8]![8]).toBe(true);
  });

  it("throws a clear error if payload exceeds max capacity", () => {
    expect(() => encodeQrMatrix("a".repeat(300))).toThrow(/maximum supported length/i);
  });
});
