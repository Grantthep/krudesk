// Thin fetch wrapper. The session cookie is sent automatically (same origin).

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T = unknown>(
  path: string,
  options: { method?: string; body?: unknown; form?: FormData } = {},
): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    method: options.method ?? (options.body || options.form ? "POST" : "GET"),
    headers: options.body ? { "Content-Type": "application/json" } : undefined,
    body: options.form ?? (options.body ? JSON.stringify(options.body) : undefined),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error ?? { code: "http_error", message: res.statusText };
    throw new ApiError(res.status, err.code, err.message);
  }
  return data as T;
}

// ---- response types (mirror the FastAPI schemas; see /api/docs) ----

export type Role = "owner" | "teacher" | "parent";
export type SchoolRole = { id: string; name: string; role: Role };
export type Me = {
  user: { id: string; email: string; full_name: string };
  active_school: SchoolRole | null;
  schools: SchoolRole[];
};
export type Page<T> = { items: T[]; total: number; limit: number; offset: number };
export type Slot = { weekday: number; start_time: string; end_time: string };
export type StudentBrief = { id: string; full_name: string; nickname: string | null };
export type Student = StudentBrief & {
  parents: { user_id: string; full_name: string; email: string }[];
};
export type SchoolClass = {
  id: string;
  name: string;
  subject: string | null;
  teacher_user_id: string | null;
  teacher_name: string | null;
  monthly_fee_satang: number;
  active: boolean;
  schedule: Slot[];
  student_count: number;
};
export type ClassDetail = SchoolClass & { students: StudentBrief[] };
export type Session = {
  class_id: string;
  class_name: string;
  session_date: string;
  starts_at: string;
  ends_at: string;
  teacher_name: string | null;
  students: StudentBrief[];
};
export type AttendanceStatus = "present" | "absent" | "late";
export type SessionAttendance = {
  class_id: string;
  class_name: string;
  session_date: string;
  note: string | null;
  records: (StudentBrief & { student_id: string; status: AttendanceStatus | null })[];
};
export type InvoiceStatus = "draft" | "sent" | "slip_uploaded" | "paid" | "overdue";
export type Invoice = {
  id: string;
  student_id: string;
  student_name: string;
  period: string;
  status: InvoiceStatus;
  due_date: string;
  total_satang: number;
  sent_at: string | null;
  paid_at: string | null;
};
export type InvoiceDetail = Invoice & {
  school_name: string;
  items: { class_id: string | null; description: string; amount_satang: number }[];
  slips: { id: string; content_type: string; uploaded_at: string }[];
  promptpay_payload: string | null;
};
export type Member = {
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  joined_at: string;
};
export type Invite = {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
  invite_url?: string;
};
export type AuditEntry = {
  id: number;
  actor_name: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  created_at: string;
};
export type ReportRow = {
  student_id: string;
  student_name: string;
  class_id: string;
  class_name: string;
  present: number;
  late: number;
  absent: number;
  attendance_rate: number;
};
