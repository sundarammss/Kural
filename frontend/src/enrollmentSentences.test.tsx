import { expect, it } from "vitest";
import { enrollmentSentences, selectSentences } from "./enrollmentSentences";

it("selects three distinct sentences from the English pool", () => {
  const selection = selectSentences();
  expect(selection).toHaveLength(3);
  expect(new Set(selection).size).toBe(3);
  selection.forEach((sentence) =>
    expect(enrollmentSentences.en).toContain(sentence),
  );
});

it("validates and preserves a configurable sentence pool", () => {
  const pool = Object.freeze(["A", "B", "C", "B"]);
  expect(selectSentences(pool).sort()).toEqual(["A", "B", "C"]);
  expect(() => selectSentences(["A", "A", "B"])).toThrow();
});
