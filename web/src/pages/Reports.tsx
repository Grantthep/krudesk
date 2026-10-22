import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ReportRow } from "../api";
import { Card, ErrorText, Label, Loading, field, td, th } from "../components/ui";
import { addDays, todayBkk } from "../format";

export function Reports() {
  const [to, setTo] = useState(todayBkk());
  const [from, setFrom] = useState(addDays(todayBkk(), -30));
  const q = useQuery({
    queryKey: ["report", from, to],
    queryFn: () => api<ReportRow[]>(`/reports/attendance?from=${from}&to=${to}`),
  });
  return (
    <Card title="Attendance report">
      <div className="mb-4 flex gap-3">
        <Label text="From"><input type="date" className={field} value={from} onChange={(e) => setFrom(e.target.value)} /></Label>
        <Label text="To"><input type="date" className={field} value={to} onChange={(e) => setTo(e.target.value)} /></Label>
      </div>
      {q.isLoading && <Loading />}
      <ErrorText error={q.error} />
      {q.data && (
        <table className="w-full">
          <thead>
            <tr>
              <th className={th}>Student</th><th className={th}>Class</th><th className={th}>Present</th>
              <th className={th}>Late</th><th className={th}>Absent</th><th className={th}>Rate</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {q.data.map((r) => (
              <tr key={r.student_id + r.class_id}>
                <td className={td}>{r.student_name}</td>
                <td className={td}>{r.class_name}</td>
                <td className={td}>{r.present}</td>
                <td className={td}>{r.late}</td>
                <td className={td}>{r.absent}</td>
                <td className={`${td} font-medium ${r.attendance_rate < 0.8 ? "text-rose-600" : "text-emerald-700"}`}>
                  {Math.round(r.attendance_rate * 100)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {q.data && !q.data.length && <p className="text-sm text-slate-500">No attendance recorded in this range.</p>}
    </Card>
  );
}
