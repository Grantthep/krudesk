import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Me } from "../api";
import { useSessionChanged } from "../App";
import { Button, Card, ErrorText, Label, Loading, field } from "../components/ui";

const DEMO_ACCOUNTS: [string, string][] = [
  ["owner@sukhumvit.example.com", "Owner · Sukhumvit"],
  ["somchai@sukhumvit.example.com", "Teacher · Sukhumvit"],
  ["nida@example.com", "Parent · Sukhumvit"],
  ["ploy@example.com", "Teacher at one school, parent at the other"],
  ["owner@chiangmai.example.com", "Owner · Chiang Mai"],
];

function useLoggedIn() {
  const sessionChanged = useSessionChanged();
  const navigate = useNavigate();
  return (me: Me) => {
    sessionChanged(me);
    navigate("/");
  };
}

function Shell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-md space-y-4 px-4 py-12">
      <h1 className="text-center text-2xl font-bold text-indigo-700">KruDesk</h1>
      <Card title={title}>{children}</Card>
    </div>
  );
}

export function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const done = useLoggedIn();
  const login = useMutation({
    mutationFn: () => api<Me>("/auth/login", { body: { email, password } }),
    onSuccess: done,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    login.mutate();
  };

  return (
    <Shell title="Log in">
      <form onSubmit={submit} className="space-y-3">
        <Label text="Email">
          <input className={field} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Label>
        <Label text="Password">
          <input className={field} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Label>
        <ErrorText error={login.error} />
        <Button className="w-full" disabled={login.isPending}>
          Log in
        </Button>
      </form>
      <p className="mt-3 text-center text-sm">
        New school? <Link to="/signup" className="text-indigo-700 hover:underline">Create one</Link>
      </p>
      <div className="mt-4 border-t border-slate-200 pt-3">
        <p className="mb-2 text-xs font-semibold uppercase text-slate-500">
          Demo accounts (password: demo1234)
        </p>
        <ul className="space-y-1 text-sm">
          {DEMO_ACCOUNTS.map(([demoEmail, label]) => (
            <li key={demoEmail}>
              <button
                type="button"
                className="text-left text-indigo-700 hover:underline"
                onClick={() => {
                  setEmail(demoEmail);
                  setPassword("demo1234");
                }}
              >
                {label}
              </button>
              <span className="ml-1 text-xs text-slate-400">{demoEmail}</span>
            </li>
          ))}
        </ul>
      </div>
    </Shell>
  );
}

export function Signup() {
  const [form, setForm] = useState({
    school_name: "",
    full_name: "",
    email: "",
    password: "",
    promptpay_id: "",
  });
  const done = useLoggedIn();
  const signup = useMutation({
    mutationFn: () =>
      api<Me>("/auth/signup", { body: { ...form, promptpay_id: form.promptpay_id || null } }),
    onSuccess: done,
  });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [k]: e.target.value });

  return (
    <Shell title="Create your school">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          signup.mutate();
        }}
        className="space-y-3"
      >
        <Label text="School name">
          <input className={field} required minLength={2} value={form.school_name} onChange={set("school_name")} />
        </Label>
        <Label text="Your name">
          <input className={field} required value={form.full_name} onChange={set("full_name")} />
        </Label>
        <Label text="Email">
          <input className={field} type="email" autoComplete="email" required value={form.email} onChange={set("email")} />
        </Label>
        <Label text="Password (8+ characters)">
          <input className={field} type="password" autoComplete="new-password" required minLength={8} value={form.password} onChange={set("password")} />
        </Label>
        <Label text="PromptPay ID (optional: mobile or tax ID)">
          <input className={field} value={form.promptpay_id} onChange={set("promptpay_id")} />
        </Label>
        <ErrorText error={signup.error} />
        <Button className="w-full" disabled={signup.isPending}>
          Create school
        </Button>
      </form>
      <p className="mt-3 text-center text-sm">
        <Link to="/login" className="text-indigo-700 hover:underline">Back to log in</Link>
      </p>
    </Shell>
  );
}

type InvitePreview = { school_name: string; email: string; role: string; has_account: boolean };

export function AcceptInvite() {
  const { token = "" } = useParams();
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const done = useLoggedIn();
  const preview = useQuery({
    queryKey: ["invite", token],
    queryFn: () => api<InvitePreview>(`/invites/${token}`),
  });
  const accept = useMutation({
    mutationFn: () =>
      api<Me>(`/invites/${token}/accept`, {
        body: { password, full_name: preview.data?.has_account ? null : fullName },
      }),
    onSuccess: done,
  });

  if (preview.isLoading) return <Shell title="Invitation"><Loading /></Shell>;
  if (!preview.data)
    return (
      <Shell title="Invitation">
        <p className="text-sm">This invite link is invalid, expired, or already used.</p>
      </Shell>
    );
  const inv = preview.data;
  return (
    <Shell title={`Join ${inv.school_name}`}>
      <p className="mb-3 text-sm text-slate-600">
        {inv.email} is invited as <strong>{inv.role}</strong>.
        {inv.has_account && " Enter your existing KruDesk password to add this school."}
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          accept.mutate();
        }}
        className="space-y-3"
      >
        {!inv.has_account && (
          <Label text="Your name">
            <input className={field} required value={fullName} onChange={(e) => setFullName(e.target.value)} />
          </Label>
        )}
        <Label text={inv.has_account ? "Your password" : "Choose a password (8+ characters)"}>
          <input className={field} type="password" autoComplete={inv.has_account ? "current-password" : "new-password"} required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />
        </Label>
        <ErrorText error={accept.error} />
        <Button className="w-full" disabled={accept.isPending}>
          Accept invitation
        </Button>
      </form>
    </Shell>
  );
}
