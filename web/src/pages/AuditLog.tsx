import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type AuditEntry, type Page } from "../api";
import { Card, ErrorText, Loading, Pager, td, th } from "../components/ui";
import { dateTimeBkk } from "../format";

const summary = (v: Record<string, unknown> | null) =>
  v ? Object.entries(v).map(([k, x]) => `${k}: ${x}`).join(", ") : "—";

export function AuditLog() {
  const [offset, setOffset] = useState(0);
  const q = useQuery({
    queryKey: ["audit", offset],
    queryFn: () => api<Page<AuditEntry>>(`/audit-log?offset=${offset}`),
  });
  return (
    <Card title="Audit log">
      {q.isLoading && <Loading />}
      <ErrorText error={q.error} />
      {q.data && (
        <table className="w-full">
          <thead>
            <tr>
              <th className={th}>When</th><th className={th}>Who</th><th className={th}>Action</th>
              <th className={th}>Before</th><th className={th}>After</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {q.data.items.map((e) => (
              <tr key={e.id}>
                <td className={`${td} whitespace-nowrap`}>{dateTimeBkk(e.created_at)}</td>
                <td className={td}>{e.actor_name ?? "—"}</td>
                <td className={td}><code className="text-xs">{e.action}</code></td>
                <td className={td}>{summary(e.before)}</td>
                <td className={td}>{summary(e.after)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {q.data && <Pager page={q.data} onOffset={setOffset} />}
    </Card>
  );
}
