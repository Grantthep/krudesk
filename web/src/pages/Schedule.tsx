import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type Session } from "../api";
import { useMe } from "../App";
import { Button, Card, ErrorText, Loading } from "../components/ui";
import { addDays, dayLabel, timeBkk, todayBkk } from "../format";

/** Monday of the week containing `iso` (dates are Bangkok calendar dates). */
function mondayOf(iso: string): string {
  const weekday = (new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7;
  return addDays(iso, -weekday);
}

export function Schedule() {
  const role = useMe().data?.active_school?.role;
  const today = todayBkk();
  const [from, setFrom] = useState(mondayOf(today));
  const to = addDays(from, 6);
  const q = useQuery({
    queryKey: ["schedule", from],
    queryFn: () => api<Session[]>(`/schedule?from=${from}&to=${to}`),
  });

  const days = Array.from({ length: 7 }, (_, i) => addDays(from, i));
  return (
    <Card
      title={`Week of ${dayLabel(from)} (Bangkok time)`}
      actions={
        <>
          <Button variant="secondary" onClick={() => setFrom(addDays(from, -7))}>←</Button>
          <Button variant="secondary" onClick={() => setFrom(mondayOf(today))}>This week</Button>
          <Button variant="secondary" onClick={() => setFrom(addDays(from, 7))}>→</Button>
        </>
      }
    >
      {q.isLoading && <Loading />}
      <ErrorText error={q.error} />
      <div className="grid gap-3 md:grid-cols-7">
        {days.map((day) => {
          const sessions = q.data?.filter((s) => s.session_date === day) ?? [];
          return (
            <div key={day} className={`rounded-md border p-2 ${day === today ? "border-indigo-400 bg-indigo-50" : "border-slate-200"}`}>
              <div className="mb-2 text-xs font-semibold text-slate-500">{dayLabel(day)}</div>
              {sessions.length === 0 && <div className="text-xs text-slate-400">—</div>}
              {sessions.map((s) => {
                const canMark = role !== "parent" && day <= today;
                const body = (
                  <>
                    <div className="text-sm font-medium">{s.class_name}</div>
                    <div className="text-xs text-slate-600">
                      {timeBkk(s.starts_at)}–{timeBkk(s.ends_at)}
                      {s.teacher_name && ` · ${s.teacher_name}`}
                    </div>
                    {role === "parent" && (
                      <div className="text-xs text-slate-500">
                        {s.students.map((st) => st.nickname ?? st.full_name).join(", ")}
                      </div>
                    )}
                  </>
                );
                return canMark ? (
                  <Link
                    key={s.class_id + s.starts_at}
                    to={`/classes/${s.class_id}/sessions/${day}`}
                    className="mb-2 block rounded bg-white p-2 shadow-sm hover:ring-1 hover:ring-indigo-300"
                  >
                    {body}
                  </Link>
                ) : (
                  <div key={s.class_id + s.starts_at} className="mb-2 rounded bg-white p-2 shadow-sm">
                    {body}
                  </div>
                );
              })}
            </div>
          );
        })}
      </div>
      {role !== "parent" && (
        <p className="mt-3 text-xs text-slate-500">Click a past or today's session to take attendance.</p>
      )}
    </Card>
  );
}
