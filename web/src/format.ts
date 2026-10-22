export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]; // 0 = Monday, like the API

const TZ = "Asia/Bangkok";

/** 250000 satang -> "฿2,500.00" */
export function baht(satang: number): string {
  return new Intl.NumberFormat("th-TH", { style: "currency", currency: "THB" }).format(
    satang / 100,
  );
}

/** "17:00:00" -> "17:00" */
export const hhmm = (t: string) => t.slice(0, 5);

/** Today's date in Bangkok as YYYY-MM-DD, whatever the browser's timezone is. */
export function todayBkk(now: Date = new Date()): string {
  return now.toLocaleDateString("sv-SE", { timeZone: TZ }); // sv-SE formats as YYYY-MM-DD
}

export function addDays(isoDate: string, days: number): string {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** "2026-10-01" -> "October 2026" */
export function monthLabel(isoDate: string): string {
  return new Date(`${isoDate}T00:00:00Z`).toLocaleDateString("en-GB", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** "2026-10-19" -> "Mon 19 Oct" */
export function dayLabel(isoDate: string): string {
  return new Date(`${isoDate}T00:00:00Z`).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

/** ISO timestamp -> Bangkok local "HH:MM" */
export function timeBkk(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: TZ,
  });
}

export function dateTimeBkk(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", { timeZone: TZ, dateStyle: "medium", timeStyle: "short" });
}
