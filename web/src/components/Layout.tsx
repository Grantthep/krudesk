import { useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { api, type Me, type Role } from "../api";

// The UI only hides links; the API enforces every permission on its own.
const NAV: Record<Role, [string, string][]> = {
  owner: [
    ["/", "Schedule"],
    ["/classes", "Classes"],
    ["/students", "Students"],
    ["/invoices", "Invoices"],
    ["/reports", "Attendance"],
    ["/people", "People"],
    ["/audit", "Audit log"],
    ["/settings", "Settings"],
  ],
  teacher: [
    ["/", "Schedule"],
    ["/classes", "My classes"],
    ["/students", "Students"],
  ],
  parent: [
    ["/", "Schedule"],
    ["/students", "My children"],
    ["/invoices", "Invoices"],
  ],
};

export default function Layout({ me, children }: { me: Me; children: ReactNode }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const school = me.active_school;

  async function switchSchool(id: string) {
    await api("/auth/switch-school", { body: { school_id: id } });
    qc.clear(); // every cached query belonged to the previous school
    navigate("/");
    await qc.invalidateQueries();
  }

  async function logout() {
    await api("/auth/logout", { method: "POST" });
    qc.clear();
    navigate("/login");
    await qc.invalidateQueries();
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-3 px-4 py-3">
          <span className="text-lg font-bold text-indigo-700">KruDesk</span>
          {me.schools.length > 1 ? (
            <select
              aria-label="School"
              className="rounded-md border border-slate-300 px-2 py-1 text-sm"
              value={school?.id ?? ""}
              onChange={(e) => switchSchool(e.target.value)}
            >
              {me.schools.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.role})
                </option>
              ))}
            </select>
          ) : (
            <span className="text-sm text-slate-600">
              {school?.name} {school && <span className="text-slate-400">· {school.role}</span>}
            </span>
          )}
          <div className="ml-auto flex items-center gap-3 text-sm">
            <span className="text-slate-600">{me.user.full_name}</span>
            <button onClick={logout} className="text-indigo-700 hover:underline">
              Log out
            </button>
          </div>
        </div>
        {school && (
          <nav className="mx-auto flex max-w-6xl gap-1 overflow-x-auto px-4">
            {NAV[school.role].map(([to, label]) => (
              <NavLink
                key={to}
                to={to}
                end={to === "/"}
                className={({ isActive }) =>
                  `whitespace-nowrap border-b-2 px-3 py-2 text-sm ${isActive ? "border-indigo-600 font-medium text-indigo-700" : "border-transparent text-slate-600 hover:text-slate-900"}`
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
        )}
      </header>
      <main className="mx-auto max-w-6xl space-y-4 px-4 py-6">
        {school ? children : <p>You are not a member of any school yet. Ask for an invite link.</p>}
      </main>
    </div>
  );
}
