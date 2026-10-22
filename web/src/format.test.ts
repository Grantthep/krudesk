import { describe, expect, it } from "vitest";
import { addDays, baht, dayLabel, hhmm, monthLabel, todayBkk } from "./format";

describe("format", () => {
  it("formats satang as baht", () => {
    expect(baht(250000)).toBe("฿2,500.00");
    expect(baht(422)).toBe("฿4.22");
  });

  it("uses the Bangkok calendar date regardless of browser timezone", () => {
    // 18:30 UTC on Jan 1 is already Jan 2 in Bangkok (UTC+7).
    expect(todayBkk(new Date("2026-01-01T18:30:00Z"))).toBe("2026-01-02");
    expect(todayBkk(new Date("2026-01-01T16:59:00Z"))).toBe("2026-01-01");
  });

  it("does date arithmetic across month and year ends", () => {
    expect(addDays("2026-12-30", 3)).toBe("2027-01-02");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  });

  it("labels days, months and times", () => {
    expect(dayLabel("2026-10-19")).toBe("Mon 19 Oct");
    expect(monthLabel("2026-10-01")).toBe("October 2026");
    expect(hhmm("17:00:00")).toBe("17:00");
  });
});
