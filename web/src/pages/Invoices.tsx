import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Invoice, type InvoiceDetail, type InvoiceStatus, type Page } from "../api";
import { useMe } from "../App";
import { Button, Card, ErrorText, Label, Loading, Pager, StatusBadge, field, fieldBase, td, th } from "../components/ui";
import { baht, dateTimeBkk, monthLabel, todayBkk } from "../format";

const FILTERS: (InvoiceStatus | "")[] = ["", "draft", "sent", "slip_uploaded", "overdue", "paid"];

export function Invoices() {
  const isOwner = useMe().data?.active_school?.role === "owner";
  const [status, setStatus] = useState<InvoiceStatus | "">("");
  const [offset, setOffset] = useState(0);
  const q = useQuery({
    queryKey: ["invoices", status, offset],
    queryFn: () => api<Page<Invoice>>(`/invoices?offset=${offset}${status ? `&status=${status}` : ""}`),
  });
  return (
    <>
      {isOwner && <Generate />}
      <Card
        title="Invoices"
        actions={
          <select aria-label="Status filter" className={`${fieldBase} w-44`} value={status} onChange={(e) => { setStatus(e.target.value as InvoiceStatus); setOffset(0); }}>
            {FILTERS.map((f) => <option key={f} value={f}>{f ? f.replace("_", " ") : "All statuses"}</option>)}
          </select>
        }
      >
        {q.isLoading && <Loading />}
        <ErrorText error={q.error} />
        {q.data && (
          <table className="w-full">
            <thead>
              <tr>
                <th className={th}>Month</th><th className={th}>Student</th><th className={th}>Total</th>
                <th className={th}>Due</th><th className={th}>Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.items.map((i) => (
                <tr key={i.id}>
                  <td className={td}>
                    <Link to={`/invoices/${i.id}`} className="font-medium text-indigo-700 hover:underline">{monthLabel(i.period)}</Link>
                  </td>
                  <td className={td}>{i.student_name}</td>
                  <td className={td}>{baht(i.total_satang)}</td>
                  <td className={td}>{i.due_date}</td>
                  <td className={td}><StatusBadge status={i.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {q.data && !q.data.items.length && <p className="text-sm text-slate-500">No invoices.</p>}
        {q.data && <Pager page={q.data} onOffset={setOffset} />}
      </Card>
    </>
  );
}

function Generate() {
  const qc = useQueryClient();
  const [month, setMonth] = useState(todayBkk().slice(0, 7));
  const gen = useMutation({
    mutationFn: () => api<{ created: number; skipped: number }>("/invoices/generate", { body: { month } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["invoices"] }),
  });
  return (
    <Card title="Generate monthly invoices">
      <div className="flex flex-wrap items-end gap-3">
        <Label text="Month">
          <input type="month" className={field} value={month} onChange={(e) => setMonth(e.target.value)} />
        </Label>
        <Button disabled={!month || gen.isPending} onClick={() => gen.mutate()}>Generate drafts</Button>
        {gen.data && (
          <span className="text-sm text-slate-600">
            Created {gen.data.created}, skipped {gen.data.skipped} (already invoiced)
          </span>
        )}
      </div>
      <ErrorText error={gen.error} />
      <p className="mt-2 text-xs text-slate-500">One draft per enrolled student, summing their active classes. Safe to run again.</p>
    </Card>
  );
}

export function InvoiceDetailPage() {
  const { id } = useParams();
  const role = useMe().data?.active_school?.role;
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["invoice", id], queryFn: () => api<InvoiceDetail>(`/invoices/${id}`) });
  const [file, setFile] = useState<File | null>(null);
  const onDone = (data: InvoiceDetail) => {
    qc.setQueryData(["invoice", id], data);
    qc.invalidateQueries({ queryKey: ["invoices"] });
  };
  const action = useMutation({
    mutationFn: (name: "send" | "mark-paid" | "reject-slip") =>
      api<InvoiceDetail>(`/invoices/${id}/${name}`, { method: "POST" }),
    onSuccess: onDone,
  });
  const upload = useMutation({
    mutationFn: () => {
      const form = new FormData();
      form.append("file", file!);
      return api<InvoiceDetail>(`/invoices/${id}/slip`, { form });
    },
    onSuccess: (data) => {
      setFile(null);
      onDone(data);
    },
  });

  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorText error={q.error} />;
  const inv = q.data;
  const canUpload = role === "parent" && ["sent", "overdue", "slip_uploaded"].includes(inv.status);

  return (
    <div className="grid gap-4 md:grid-cols-3">
      <div className="space-y-4 md:col-span-2">
        <Card title={`${inv.school_name} · ${monthLabel(inv.period)}`} actions={<StatusBadge status={inv.status} />}>
          <p className="mb-3 text-sm text-slate-600">
            {inv.student_name} · due {inv.due_date}
            {inv.paid_at && ` · paid ${dateTimeBkk(inv.paid_at)}`}
          </p>
          <table className="w-full">
            <tbody className="divide-y divide-slate-100">
              {inv.items.map((it, n) => (
                <tr key={n}><td className={td}>{it.description}</td><td className={`${td} text-right`}>{baht(it.amount_satang)}</td></tr>
              ))}
              <tr className="font-semibold"><td className={td}>Total</td><td className={`${td} text-right`}>{baht(inv.total_satang)}</td></tr>
            </tbody>
          </table>
          {role === "owner" && (
            <div className="mt-4 flex flex-wrap gap-2">
              {inv.status === "draft" && <Button onClick={() => action.mutate("send")}>Send to parent</Button>}
              {["sent", "overdue", "slip_uploaded"].includes(inv.status) && (
                <Button onClick={() => action.mutate("mark-paid")}>Mark paid</Button>
              )}
              {inv.status === "slip_uploaded" && (
                <Button variant="danger" onClick={() => action.mutate("reject-slip")}>Reject slip</Button>
              )}
            </div>
          )}
          <ErrorText error={action.error} />
        </Card>
        {inv.slips.length > 0 && (
          <Card title="Payment slip">
            <p className="mb-2 text-xs text-slate-500">Uploaded {dateTimeBkk(inv.slips[0].uploaded_at)}</p>
            {/* Served through an authorized endpoint; the cookie goes along with the image request. */}
            <img src={`/api/v1/invoices/${inv.id}/slip?v=${inv.slips[0].id}`} alt="Payment slip" className="max-h-96 rounded border" />
          </Card>
        )}
      </div>
      <div className="space-y-4">
        {inv.promptpay_payload && inv.status !== "draft" && (
          <Card title="Pay with PromptPay">
            <div className="flex justify-center">
              <QRCodeSVG value={inv.promptpay_payload} size={200} level="M" aria-label="PromptPay QR code" />
            </div>
            <p className="mt-2 text-center text-lg font-semibold">{baht(inv.total_satang)}</p>
            <p className="text-center text-xs text-slate-500">Scan with any Thai banking app</p>
          </Card>
        )}
        {canUpload && (
          <Card title="Upload payment slip">
            <input aria-label="Slip image" type="file" accept="image/png,image/jpeg" className="text-sm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            <Button className="mt-3 w-full" disabled={!file || upload.isPending} onClick={() => upload.mutate()}>Upload</Button>
            <ErrorText error={upload.error} />
          </Card>
        )}
      </div>
    </div>
  );
}
