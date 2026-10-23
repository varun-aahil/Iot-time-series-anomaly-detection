import { describe, expect, it } from "vitest";
import { fmtNum, fmtRatio, fromPlotTime, toPlotTime } from "@/lib/format";
import { severity, numberIncidents } from "@/lib/monitor";
import type { Incident } from "@/api";

describe("number formatting", () => {
  it("uses 3 significant digits", () => expect(fmtNum(0.012345)).toBe("0.0123"));
  it("uses exponent notation below 0.001", () => expect(fmtNum(0.00042)).toBe("4.20e-4"));
  it("shows ratios as 74x", () => expect(fmtRatio(74.3)).toBe("74x"));
});

describe("local plot time", () => {
  it("round-trips through local wall-clock strings", () => {
    const t = Date.UTC(2026, 9, 16, 18, 29, 5);
    expect(fromPlotTime(toPlotTime(t))).toBe(t);
  });
});

describe("severity", () => {
  it("is amber between 1x and 3x threshold", () => expect(severity(2, 1)?.level).toBe("amber"));
  it("is red above 3x threshold", () => expect(severity(3.2, 1)?.level).toBe("red"));
});

describe("incident numbering", () => {
  it("numbers the oldest incident #1", () => {
    const mk = (start: string) => ({ start } as Incident);
    const n = numberIncidents([mk("2026-01-02"), mk("2026-01-01")]);
    expect(n.get("2026-01-01")).toBe(1);
  });
});
