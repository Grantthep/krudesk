import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../api";
import { Button, Card, ErrorText, Label, Loading, field } from "../components/ui";

type School = { id: string; name: string; promptpay_id: string | null };

export function Settings() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["school"], queryFn: () => api<School>("/school") });
  const [form, setForm] = useState({ name: "", promptpay_id: "" });
  useEffect(() => {
    if (q.data) setForm({ name: q.data.name, promptpay_id: q.data.promptpay_id ?? "" });
  }, [q.data]);
  const save = useMutation({
    mutationFn: () =>
      api<School>("/school", { method: "PATCH", body: { name: form.name, promptpay_id: form.promptpay_id || null } }),
    onSuccess: (data) => {
      qc.setQueryData(["school"], data);
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
  if (q.isLoading) return <Loading />;
  return (
    <Card title="School settings">
      <form className="max-w-md space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <Label text="School name">
          <input className={field} required minLength={2} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </Label>
        <Label text="PromptPay ID (10-digit mobile or 13-digit tax ID)">
          <input className={field} value={form.promptpay_id} onChange={(e) => setForm({ ...form, promptpay_id: e.target.value })} />
        </Label>
        <div className="flex items-center gap-3">
          <Button disabled={save.isPending}>Save</Button>
          {save.isSuccess && <span className="text-sm text-emerald-700">Saved</span>}
        </div>
        <ErrorText error={save.error ?? q.error} />
      </form>
    </Card>
  );
}
