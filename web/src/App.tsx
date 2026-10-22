import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate, Route, Routes } from "react-router-dom";
import { api, ApiError, type Me } from "./api";
import Layout from "./components/Layout";
import { Loading } from "./components/ui";
import { AcceptInvite, Login, Signup } from "./pages/Auth";
import { AuditLog } from "./pages/AuditLog";
import { ClassDetailPage, Classes } from "./pages/Classes";
import { InvoiceDetailPage, Invoices } from "./pages/Invoices";
import { People } from "./pages/People";
import { Reports } from "./pages/Reports";
import { Schedule } from "./pages/Schedule";
import { SessionPage } from "./pages/Session";
import { Settings } from "./pages/Settings";
import { StudentDetail, Students } from "./pages/Students";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/auth/me") });
}

/** Call after login, logout or switching school. */
export function useSessionChanged() {
  const qc = useQueryClient();
  return async (me?: Me) => {
    // Drop every cached query from the previous user/school, but keep the "me" query object
    // itself: App is subscribed to it, so it must be updated in place (qc.clear() would orphan it).
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    if (me) qc.setQueryData(["me"], me);
    else await qc.resetQueries({ queryKey: ["me"] }); // refetch -> 401 -> login page
  };
}

export default function App() {
  const me = useMe();
  if (me.isLoading) return <div className="p-8"><Loading /></div>;

  const loggedOut = me.error instanceof ApiError && me.error.status === 401;
  if (loggedOut || !me.data) {
    return (
      <Routes>
        <Route path="/signup" element={<Signup />} />
        <Route path="/invite/:token" element={<AcceptInvite />} />
        <Route path="*" element={<Login />} />
      </Routes>
    );
  }

  const role = me.data.active_school?.role;
  return (
    <Layout me={me.data}>
      <Routes>
        <Route path="/" element={<Schedule />} />
        <Route path="/invite/:token" element={<AcceptInvite />} />
        {role !== "parent" && <Route path="/classes" element={<Classes />} />}
        {role !== "parent" && <Route path="/classes/:id" element={<ClassDetailPage />} />}
        {role !== "parent" && (
          <Route path="/classes/:id/sessions/:date" element={<SessionPage />} />
        )}
        <Route path="/students" element={<Students />} />
        <Route path="/students/:id" element={<StudentDetail />} />
        {role !== "teacher" && <Route path="/invoices" element={<Invoices />} />}
        {role !== "teacher" && <Route path="/invoices/:id" element={<InvoiceDetailPage />} />}
        {role === "owner" && (
          <>
            <Route path="/reports" element={<Reports />} />
            <Route path="/people" element={<People />} />
            <Route path="/audit" element={<AuditLog />} />
            <Route path="/settings" element={<Settings />} />
          </>
        )}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
