import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type ClassDetail, type Member, type Page, type SchoolClass, type Slot, type Student } from "../api";
import { useMe } from "../App";
import { Button, Card, ErrorText, Label, Loading, Pager, field, fieldBase, td, th } from "../components/ui";
import { WEEKDAYS, baht, hhmm } from "../format";

const slotText = (s: Slot) => `${WEEKDAYS[s.weekday]} ${hhmm(s.start_time)}–${hhmm(s.end_time)}`;

export function Classes() {
  const isOwner = useMe().data?.active_school?.role === "owner";
  const [offset, setOffset] = useState(0);
  const q = useQuery({
    queryKey: ["classes", offset],
    queryFn: () => api<Page<SchoolClass>>(`/classes?offset=${offset}`),
  });
  return (
    <>
      {isOwner && <NewClass />}
      <Card title="Classes">
        {q.isLoading && <Loading />}
        <ErrorText error={q.error} />
        {q.data && (
          <table className="w-full">
            <thead>
              <tr>
                <th className={th}>Class</th>
                <th className={th}>Teacher</th>
                <th className={th}>Schedule</th>
                <th className={th}>Students</th>
                <th className={th}>Monthly fee</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.items.map((c) => (
                <tr key={c.id} className={c.active ? "" : "opacity-50"}>
                  <td className={td}>
                    <Link to={`/classes/${c.id}`} className="font-medium text-indigo-700 hover:underline">
                      {c.name}
                    </Link>
                    {c.subject && <span className="ml-1 text-xs text-slate-500">{c.subject}</span>}
                  </td>
                  <td className={td}>{c.teacher_name ?? "—"}</td>
                  <td className={td}>{c.schedule.map(slotText).join(", ") || "—"}</td>
                  <td className={td}>{c.student_count}</td>
                  <td className={td}>{baht(c.monthly_fee_satang)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {q.data && <Pager page={q.data} onOffset={setOffset} />}
      </Card>
    </>
  );
}

function useTeachers() {
  return useQuery({
    queryKey: ["members", "teachers"],
    queryFn: async () => {
      const [teachers, owners] = await Promise.all([
        api<Page<Member>>("/members?role=teacher&limit=200"),
        api<Page<Member>>("/members?role=owner&limit=200"),
      ]);
      return [...teachers.items, ...owners.items];
    },
  });
}

function NewClass() {
  const qc = useQueryClient();
  const teachers = useTeachers();
  const empty = { name: "", subject: "", teacher: "", fee: "", slots: [{ weekday: 0, start_time: "17:00", end_time: "18:30" }] };
  const [f, setF] = useState(empty);
  const create = useMutation({
    mutationFn: () =>
      api("/classes", {
        body: {
          name: f.name,
          subject: f.subject || null,
          teacher_user_id: f.teacher || null,
          monthly_fee_satang: Math.round(Number(f.fee) * 100),
          schedule: f.slots,
        },
      }),
    onSuccess: () => {
      setF(empty);
      qc.invalidateQueries({ queryKey: ["classes"] });
    },
  });
  const setSlot = (i: number, patch: Partial<Slot>) =>
    setF({ ...f, slots: f.slots.map((s, j) => (j === i ? { ...s, ...patch } : s)) });

  return (
    <Card title="New class">
      <form
        className="grid gap-3 md:grid-cols-4"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <Label text="Name">
          <input className={field} required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </Label>
        <Label text="Subject">
          <input className={field} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} />
        </Label>
        <Label text="Teacher">
          <select className={field} value={f.teacher} onChange={(e) => setF({ ...f, teacher: e.target.value })}>
            <option value="">— none —</option>
            {teachers.data?.map((t) => (
              <option key={t.user_id} value={t.user_id}>{t.full_name}</option>
            ))}
          </select>
        </Label>
        <Label text="Monthly fee (฿)">
          <input className={field} required type="number" min={0} step="0.01" value={f.fee} onChange={(e) => setF({ ...f, fee: e.target.value })} />
        </Label>
        <div className="space-y-2 md:col-span-4">
          <span className="text-sm font-medium text-slate-700">Weekly schedule (Bangkok time)</span>
          {f.slots.map((s, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              <select aria-label="Day" className={`${fieldBase} w-28`} value={s.weekday} onChange={(e) => setSlot(i, { weekday: Number(e.target.value) })}>
                {WEEKDAYS.map((d, n) => <option key={d} value={n}>{d}</option>)}
              </select>
              <input aria-label="Start" type="time" className={`${fieldBase} w-32`} value={s.start_time} onChange={(e) => setSlot(i, { start_time: e.target.value })} />
              <input aria-label="End" type="time" className={`${fieldBase} w-32`} value={s.end_time} onChange={(e) => setSlot(i, { end_time: e.target.value })} />
              <Button type="button" variant="secondary" onClick={() => setF({ ...f, slots: f.slots.filter((_, j) => j !== i) })}>
                Remove
              </Button>
            </div>
          ))}
          <Button type="button" variant="secondary" onClick={() => setF({ ...f, slots: [...f.slots, { weekday: 2, start_time: "17:00", end_time: "18:30" }] })}>
            Add time slot
          </Button>
        </div>
        <div className="flex items-center gap-3 md:col-span-4">
          <Button disabled={create.isPending}>Create class</Button>
          <ErrorText error={create.error} />
        </div>
      </form>
    </Card>
  );
}

export function ClassDetailPage() {
  const { id } = useParams();
  const isOwner = useMe().data?.active_school?.role === "owner";
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["class", id], queryFn: () => api<ClassDetail>(`/classes/${id}`) });
  const students = useQuery({
    queryKey: ["students", "all"],
    queryFn: () => api<Page<Student>>("/students?limit=200"),
    enabled: isOwner,
  });
  const [pick, setPick] = useState("");
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["class", id] });
    qc.invalidateQueries({ queryKey: ["classes"] });
  };
  const enroll = useMutation({
    mutationFn: (sid: string) => api(`/classes/${id}/enrollments/${sid}`, { method: "PUT" }),
    onSuccess: refresh,
  });
  const unenroll = useMutation({
    mutationFn: (sid: string) => api(`/classes/${id}/enrollments/${sid}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  const toggle = useMutation({
    mutationFn: (active: boolean) => api(`/classes/${id}`, { method: "PATCH", body: { active } }),
    onSuccess: refresh,
  });

  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorText error={q.error} />;
  const c = q.data;
  const enrolled = new Set(c.students.map((s) => s.id));
  return (
    <Card
      title={`${c.name}${c.active ? "" : " (archived)"}`}
      actions={
        isOwner && (
          <Button variant="secondary" onClick={() => toggle.mutate(!c.active)}>
            {c.active ? "Archive" : "Reactivate"}
          </Button>
        )
      }
    >
      <dl className="mb-4 grid gap-2 text-sm md:grid-cols-3">
        <div><dt className="text-slate-500">Teacher</dt><dd>{c.teacher_name ?? "—"}</dd></div>
        <div><dt className="text-slate-500">Schedule</dt><dd>{c.schedule.map(slotText).join(", ") || "—"}</dd></div>
        <div><dt className="text-slate-500">Monthly fee</dt><dd>{baht(c.monthly_fee_satang)}</dd></div>
      </dl>
      <h3 className="mb-2 text-sm font-semibold">Students ({c.students.length})</h3>
      <ul className="divide-y divide-slate-100">
        {c.students.map((s) => (
          <li key={s.id} className="flex items-center justify-between py-2 text-sm">
            <span>{s.full_name} {s.nickname && <span className="text-slate-500">({s.nickname})</span>}</span>
            {isOwner && (
              <Button variant="secondary" onClick={() => unenroll.mutate(s.id)}>Remove</Button>
            )}
          </li>
        ))}
      </ul>
      {isOwner && (
        <div className="mt-3 flex gap-2">
          <select aria-label="Student to enroll" className={`${field} max-w-xs`} value={pick} onChange={(e) => setPick(e.target.value)}>
            <option value="">Choose a student…</option>
            {students.data?.items.filter((s) => !enrolled.has(s.id)).map((s) => (
              <option key={s.id} value={s.id}>{s.full_name}</option>
            ))}
          </select>
          <Button disabled={!pick} onClick={() => { enroll.mutate(pick); setPick(""); }}>Enroll</Button>
        </div>
      )}
      <ErrorText error={enroll.error ?? unenroll.error ?? toggle.error} />
    </Card>
  );
}
