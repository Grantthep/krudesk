import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Member, type Page, type Student } from "../api";
import { useMe } from "../App";
import { Button, Card, ErrorText, Label, Loading, Pager, StatusBadge, field, fieldBase, td, th } from "../components/ui";
import { addDays, dayLabel, todayBkk } from "../format";

function useParents(enabled: boolean) {
  return useQuery({
    queryKey: ["members", "parents"],
    queryFn: () => api<Page<Member>>("/members?role=parent&limit=200"),
    enabled,
  });
}

export function Students() {
  const role = useMe().data?.active_school?.role;
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const q = useQuery({
    queryKey: ["students", offset, search],
    queryFn: () =>
      api<Page<Student>>(`/students?offset=${offset}${search ? `&q=${encodeURIComponent(search)}` : ""}`),
  });
  return (
    <>
      {role === "owner" && <NewStudent />}
      <Card
        title={role === "parent" ? "My children" : "Students"}
        actions={
          role !== "parent" && (
            <input
              aria-label="Search students"
              placeholder="Search…"
              className={`${fieldBase} w-48`}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setOffset(0);
              }}
            />
          )
        }
      >
        {q.isLoading && <Loading />}
        <ErrorText error={q.error} />
        {q.data && (
          <table className="w-full">
            <thead>
              <tr><th className={th}>Name</th><th className={th}>Nickname</th><th className={th}>Parents</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.items.map((s) => (
                <tr key={s.id}>
                  <td className={td}>
                    {role === "teacher" ? s.full_name : (
                      <Link to={`/students/${s.id}`} className="font-medium text-indigo-700 hover:underline">{s.full_name}</Link>
                    )}
                  </td>
                  <td className={td}>{s.nickname ?? "—"}</td>
                  <td className={td}>{s.parents.map((p) => p.full_name).join(", ") || "—"}</td>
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

function NewStudent() {
  const qc = useQueryClient();
  const parents = useParents(true);
  const [f, setF] = useState({ full_name: "", nickname: "", parent: "" });
  const create = useMutation({
    mutationFn: () =>
      api("/students", {
        body: {
          full_name: f.full_name,
          nickname: f.nickname || null,
          parent_user_ids: f.parent ? [f.parent] : [],
        },
      }),
    onSuccess: () => {
      setF({ full_name: "", nickname: "", parent: "" });
      qc.invalidateQueries({ queryKey: ["students"] });
    },
  });
  return (
    <Card title="New student">
      <form className="grid gap-3 md:grid-cols-4" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
        <Label text="Full name">
          <input className={field} required value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
        </Label>
        <Label text="Nickname">
          <input className={field} value={f.nickname} onChange={(e) => setF({ ...f, nickname: e.target.value })} />
        </Label>
        <Label text="Parent">
          <select className={field} value={f.parent} onChange={(e) => setF({ ...f, parent: e.target.value })}>
            <option value="">— invite parents in People —</option>
            {parents.data?.items.map((p) => <option key={p.user_id} value={p.user_id}>{p.full_name}</option>)}
          </select>
        </Label>
        <div className="flex items-end"><Button disabled={create.isPending}>Add student</Button></div>
      </form>
      <ErrorText error={create.error} />
    </Card>
  );
}

type AttendanceEntry = { session_date: string; class_name: string; status: string };

export function StudentDetail() {
  const { id } = useParams();
  const isOwner = useMe().data?.active_school?.role === "owner";
  const qc = useQueryClient();
  const today = todayBkk();
  const from = addDays(today, -60);
  const student = useQuery({ queryKey: ["student", id], queryFn: () => api<Student>(`/students/${id}`) });
  const history = useQuery({
    queryKey: ["student-attendance", id],
    queryFn: () => api<AttendanceEntry[]>(`/students/${id}/attendance?from=${from}&to=${today}`),
  });
  const parents = useParents(isOwner);
  const [pick, setPick] = useState("");
  const link = useMutation({
    mutationFn: (uid: string) => api(`/students/${id}/parents/${uid}`, { method: "PUT" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["student", id] }),
  });
  const unlink = useMutation({
    mutationFn: (uid: string) => api(`/students/${id}/parents/${uid}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["student", id] }),
  });

  if (student.isLoading) return <Loading />;
  if (!student.data) return <ErrorText error={student.error} />;
  const s = student.data;
  const linked = new Set(s.parents.map((p) => p.user_id));
  const counts = (history.data ?? []).reduce<Record<string, number>>((acc, a) => ({ ...acc, [a.status]: (acc[a.status] ?? 0) + 1 }), {});

  return (
    <>
      <Card title={`${s.full_name}${s.nickname ? ` (${s.nickname})` : ""}`}>
        <h3 className="mb-1 text-sm font-semibold">Parents</h3>
        <ul className="mb-2 text-sm">
          {s.parents.map((p) => (
            <li key={p.user_id} className="flex items-center gap-2 py-1">
              {p.full_name} <span className="text-slate-500">{p.email}</span>
              {isOwner && <button className="text-xs text-rose-600 hover:underline" onClick={() => unlink.mutate(p.user_id)}>unlink</button>}
            </li>
          ))}
          {!s.parents.length && <li className="text-slate-500">None linked</li>}
        </ul>
        {isOwner && (
          <div className="flex gap-2">
            <select aria-label="Parent to link" className={`${field} max-w-xs`} value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">Link a parent…</option>
              {parents.data?.items.filter((p) => !linked.has(p.user_id)).map((p) => (
                <option key={p.user_id} value={p.user_id}>{p.full_name}</option>
              ))}
            </select>
            <Button disabled={!pick} onClick={() => { link.mutate(pick); setPick(""); }}>Link</Button>
          </div>
        )}
        <ErrorText error={link.error ?? unlink.error} />
      </Card>
      <Card title="Attendance (last 60 days)">
        <p className="mb-2 text-sm text-slate-600">
          {["present", "late", "absent"].map((k) => `${counts[k] ?? 0} ${k}`).join(" · ")}
        </p>
        <ErrorText error={history.error} />
        <ul className="divide-y divide-slate-100">
          {history.data?.map((a) => (
            <li key={a.session_date + a.class_name} className="flex justify-between py-1.5 text-sm">
              <span>{dayLabel(a.session_date)} · {a.class_name}</span>
              <StatusBadge status={a.status} />
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
