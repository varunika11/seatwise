import { describe, expect, it } from "vitest";
import { LINE_CAP, cityKey, linesFor } from "../mapLines.js";

function pair(id) {
  return { student_id: id, student_lat: 0, student_lng: 0, center_code: "C", center_lat: 0, center_lng: 0, distance_km: 1 };
}

const studentCity = { S1: "Delhi", S2: " delhi ", S3: "Mumbai" };
const pairs = [pair("S1"), pair("S2"), pair("S3")];

describe("linesFor", () => {
  it("draws no lines for all cities", () => {
    expect(linesFor("", pairs, studentCity)).toEqual({ lines: [], total: 0 });
  });

  it("only draws lines for the chosen city (matched like the backend: trimmed, case-insensitive)", () => {
    const { lines, total } = linesFor("delhi", pairs, studentCity);
    expect(lines.map((p) => p.student_id)).toEqual(["S1", "S2"]);
    expect(total).toBe(2);
  });

  it("caps the number of lines but reports the full count", () => {
    const many = Array.from({ length: LINE_CAP + 50 }, (_, i) => pair(`D${i}`));
    const cities = Object.fromEntries(many.map((p) => [p.student_id, "Delhi"]));
    const { lines, total } = linesFor("delhi", many, cities);
    expect(lines).toHaveLength(LINE_CAP);
    expect(total).toBe(LINE_CAP + 50);
    expect(linesFor("delhi", many, cities, 10).lines).toHaveLength(10);
  });

  it("ignores pairs whose student is unknown", () => {
    expect(linesFor("delhi", [pair("S9")], studentCity).total).toBe(0);
  });
});

describe("cityKey", () => {
  it("normalises like the backend", () => {
    expect(cityKey("  New Delhi ")).toBe("new delhi");
  });
});
