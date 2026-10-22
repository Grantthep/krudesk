import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { api, type AttendanceStatus, type SessionAttendance } from "../api";
import { Button, Card, ErrorText, Loading, field } from "../components/ui";
import { dayLabel } from "../format";

const STATUSES: AttendanceStatus[] = ["present", "late", "absent"];

export function SessionPage() {
  const { id, date } = useParams();
  const url = `/classes/${id}/sessions/${date}`;
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["session", id, date],
    queryFn: () => api<SessionAttendance>(`${url}/attendance`),
  });
  // Local edits on top of what the server returned.
  const [marks, setMarks] = useState<Record<string, AttendanceStatus>>({});
  const [note, setNote] = useState<string | null>(null);

  const onSaved = (data: SessionAttendance) => {
    qc.setQueryData(["session", id, date], data);
    setMarks({});
  };
  const save = useMutation({
    mutationFn: () =>
      api<SessionAttendance>(`${url}/attendance`, {
        method: "PUT",
        body: { records: Object.entries(marks).map(([student_id, status]) => ({ student_id, status })) },
      }),
    onSuccess: onSaved,
  });
  const saveNote = useMutation({
    mutationFn: () => api<SessionAttendance>(`${url}/note`, { method: "PUT", body: { body: note } }),
    onSuccess: (data) => {
      onSaved(data);
      setNote(null);
    },
  });

  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorText error={q.error} />;
  const s = q.data;
  const markAll = () =>
    setMarks(Object.fromEntries(s.records.map((r) => [r.student_id, "present" as const])));

  return (
    <>
      <Card
        title={`${s.class_name} · ${dayLabel(s.session_date)}`}
        actions={<Button variant="secondary" onClick={markAll}>Everyone present</Button>}
      >
        <ul className="divide-y divide-slate-100">
          {s.records.map((r) => {
            const current = marks[r.student_id] ?? r.status;
            return (
              <li key={r.student_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span className="text-sm">
                  {r.full_name} {r.nickname && <span className="text-slate-500">({r.nickname})</span>}
                </span>
                <div className="flex gap-1" role="radiogroup" aria-label={`Attendance for ${r.full_name}`}>
                  {STATUSES.map((st) => (
                    <button
                      key={st}
                      role="radio"
                      aria-checked={current === st}
                      onClick={() => setMarks({ ...marks, [r.student_id]: st })}
                      className={`rounded-md border px-2 py-1 text-xs capitalize ${current === st ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-300 bg-white"}`}
                    >
                      {st}
                    </button>
                  ))}
                </div>
              </li>
            );
          })}
        </ul>
        <div className="mt-3 flex items-center gap-3">
          <Button disabled={!Object.keys(marks).length || save.isPending} onClick={() => save.mutate()}>
            Save attendance
          </Button>
          {save.isSuccess && !Object.keys(marks).length && <span className="text-sm text-emerald-700">Saved</span>}
          <ErrorText error={save.error} />
        </div>
      </Card>
      <Card title="Lesson note">
        <textarea
          className={`${field} h-24`}
          maxLength={2000}
          placeholder="What did the class cover today?"
          value={note ?? s.note ?? ""}
          onChange={(e) => setNote(e.target.value)}
        />
        <div className="mt-2 flex items-center gap-3">
          <Button disabled={!note || saveNote.isPending} onClick={() => saveNote.mutate()}>
            Save note
          </Button>
          <ErrorText error={saveNote.error} />
        </div>
      </Card>
    </>
  );
}
