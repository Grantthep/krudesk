import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Invite, type Member, type Page, type Role } from "../api";
import { useMe } from "../App";
import { Button, Card, ErrorText, Label, Loading, Pager, field, fieldBase, td, th } from "../components/ui";
import { dateTimeBkk } from "../format";

export function People() {
  const me = useMe().data!;
  const qc = useQueryClient();
  const [offset, setOffset] = useState(0);
  const members = useQuery({
    queryKey: ["members", offset],
    queryFn: () => api<Page<Member>>(`/members?offset=${offset}`),
  });
  const invites = useQuery({ queryKey: ["invites"], queryFn: () => api<Page<Invite>>("/invites") });
  const remove = useMutation({
    mutationFn: (uid: string) => api(`/members/${uid}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["members"] }),
  });

  return (
    <>
      <InviteForm />
      <Card title="Members">
        {members.isLoading && <Loading />}
        {members.data && (
          <table className="w-full">
            <thead><tr><th className={th}>Name</th><th className={th}>Email</th><th className={th}>Role</th><th className={th} /></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {members.data.items.map((m) => (
                <tr key={m.user_id}>
                  <td className={td}>{m.full_name}</td>
                  <td className={td}>{m.email}</td>
                  <td className={`${td} capitalize`}>{m.role}</td>
                  <td className={`${td} text-right`}>
                    {m.user_id !== me.user.id && (
                      <button
                        className="text-xs text-rose-600 hover:underline"
                        onClick={() => confirm(`Remove ${m.full_name} from the school?`) && remove.mutate(m.user_id)}
                      >
                        Remove
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {members.data && <Pager page={members.data} onOffset={setOffset} />}
        <ErrorText error={members.error ?? remove.error} />
      </Card>
      <Card title="Invites">
        <ul className="divide-y divide-slate-100 text-sm">
          {invites.data?.items.map((i) => (
            <li key={i.id} className="flex justify-between py-2">
              <span>{i.email} <span className="capitalize text-slate-500">({i.role})</span></span>
              <span className="text-slate-500">
                {i.accepted_at ? `accepted ${dateTimeBkk(i.accepted_at)}` : `expires ${dateTimeBkk(i.expires_at)}`}
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function InviteForm() {
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("parent");
  const invite = useMutation({
    mutationFn: () => api<Invite>("/invites", { body: { email, role } }),
    onSuccess: () => {
      setEmail("");
      qc.invalidateQueries({ queryKey: ["invites"] });
    },
  });
  return (
    <Card title="Invite a teacher or parent">
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); invite.mutate(); }}>
        <Label text="Email">
          <input type="email" required className={`${fieldBase} w-64`} value={email} onChange={(e) => setEmail(e.target.value)} />
        </Label>
        <Label text="Role">
          <select className={field} value={role} onChange={(e) => setRole(e.target.value as Role)}>
            <option value="parent">Parent</option>
            <option value="teacher">Teacher</option>
            <option value="owner">Owner</option>
          </select>
        </Label>
        <Button disabled={invite.isPending}>Create invite link</Button>
      </form>
      <ErrorText error={invite.error} />
      {invite.data?.invite_url && (
        <div className="mt-3 rounded-md bg-slate-100 p-3 text-sm">
          <p className="mb-1 text-slate-600">Send this link (email delivery isn't set up; it is also logged by the API):</p>
          <code className="break-all">{invite.data.invite_url}</code>
        </div>
      )}
    </Card>
  );
}
