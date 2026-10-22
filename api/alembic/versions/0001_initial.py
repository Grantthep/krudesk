"""Initial schema with row-level security.

Revision ID: 0001
Revises:
"""

from alembic import op

from app.config import settings

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP_ROLE = "krudesk_app"

# Tables with a tenant_id column; each gets the same isolation policy.
TENANT_TABLES = [
    "memberships",
    "invites",
    "students",
    "student_parents",
    "classes",
    "class_schedules",
    "enrollments",
    "attendance",
    "lesson_notes",
    "invoices",
    "invoice_items",
    "payment_slips",
    "audit_log",
]

# Every tenant table defaults tenant_id to the current request's tenant.
T = "tenant_id uuid NOT NULL DEFAULT app_tenant() REFERENCES tenants(id) ON DELETE CASCADE"

SCHEMA = [
    "CREATE EXTENSION IF NOT EXISTS citext",
    # nullif: after a SET LOCAL ends, the setting reads as '' (not NULL) on that connection.
    """CREATE FUNCTION app_tenant() RETURNS uuid LANGUAGE sql STABLE AS
       $$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$""",
    """CREATE FUNCTION app_user() RETURNS uuid LANGUAGE sql STABLE AS
       $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$""",
    # ---- global tables ----
    """CREATE TABLE users (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        email citext NOT NULL UNIQUE,
        password_hash text NOT NULL,
        full_name text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now())""",
    """CREATE TABLE tenants (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        name text NOT NULL,
        promptpay_id text,
        created_at timestamptz NOT NULL DEFAULT now())""",
    """CREATE TABLE auth_sessions (
        token_hash text PRIMARY KEY,
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        active_tenant_id uuid REFERENCES tenants(id) ON DELETE SET NULL,
        expires_at timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now())""",
    """CREATE TABLE login_attempts (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        email citext NOT NULL,
        ip text NOT NULL,
        attempted_at timestamptz NOT NULL DEFAULT now())""",
    "CREATE INDEX ON login_attempts (email, ip, attempted_at)",
    # ---- tenant tables ----
    # Composite foreign keys (tenant_id, x_id) make cross-tenant references impossible:
    # plain FK checks bypass RLS, so a single-column FK could point at another school's row.
    f"""CREATE TABLE memberships (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        role text NOT NULL CHECK (role IN ('owner', 'teacher', 'parent')),
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (tenant_id, user_id))""",
    "CREATE INDEX ON memberships (user_id)",
    f"""CREATE TABLE invites (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        email citext NOT NULL,
        role text NOT NULL CHECK (role IN ('owner', 'teacher', 'parent')),
        token_hash text NOT NULL UNIQUE,
        invited_by uuid REFERENCES users(id) ON DELETE SET NULL,
        expires_at timestamptz NOT NULL,
        accepted_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now())""",
    "CREATE INDEX ON invites (tenant_id)",
    f"""CREATE TABLE students (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        full_name text NOT NULL,
        nickname text,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (tenant_id, id))""",
    f"""CREATE TABLE student_parents (
        {T},
        student_id uuid NOT NULL,
        parent_user_id uuid NOT NULL,
        PRIMARY KEY (student_id, parent_user_id),
        FOREIGN KEY (tenant_id, student_id) REFERENCES students(tenant_id, id) ON DELETE CASCADE,
        FOREIGN KEY (tenant_id, parent_user_id)
            REFERENCES memberships(tenant_id, user_id) ON DELETE CASCADE)""",
    "CREATE INDEX ON student_parents (parent_user_id)",
    f"""CREATE TABLE classes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        name text NOT NULL,
        subject text,
        teacher_user_id uuid,
        monthly_fee_satang integer NOT NULL CHECK (monthly_fee_satang >= 0),
        active boolean NOT NULL DEFAULT true,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (tenant_id, id),
        FOREIGN KEY (tenant_id, teacher_user_id)
            REFERENCES memberships(tenant_id, user_id) ON DELETE SET NULL (teacher_user_id))""",
    f"""CREATE TABLE class_schedules (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        class_id uuid NOT NULL,
        weekday smallint NOT NULL CHECK (weekday BETWEEN 0 AND 6),
        start_time time NOT NULL,
        end_time time NOT NULL CHECK (end_time > start_time),
        FOREIGN KEY (tenant_id, class_id) REFERENCES classes(tenant_id, id) ON DELETE CASCADE)""",
    "CREATE INDEX ON class_schedules (class_id)",
    f"""CREATE TABLE enrollments (
        {T},
        class_id uuid NOT NULL,
        student_id uuid NOT NULL,
        enrolled_on date NOT NULL DEFAULT current_date,
        PRIMARY KEY (class_id, student_id),
        FOREIGN KEY (tenant_id, class_id) REFERENCES classes(tenant_id, id) ON DELETE CASCADE,
        FOREIGN KEY (tenant_id, student_id) REFERENCES students(tenant_id, id) ON DELETE CASCADE)""",
    "CREATE INDEX ON enrollments (student_id)",
    f"""CREATE TABLE attendance (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        class_id uuid NOT NULL,
        student_id uuid NOT NULL,
        session_date date NOT NULL,
        status text NOT NULL CHECK (status IN ('present', 'absent', 'late')),
        marked_by uuid REFERENCES users(id) ON DELETE SET NULL,
        updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (class_id, student_id, session_date),
        FOREIGN KEY (tenant_id, class_id) REFERENCES classes(tenant_id, id) ON DELETE CASCADE,
        FOREIGN KEY (tenant_id, student_id) REFERENCES students(tenant_id, id) ON DELETE CASCADE)""",
    "CREATE INDEX ON attendance (tenant_id, session_date)",
    f"""CREATE TABLE lesson_notes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        class_id uuid NOT NULL,
        session_date date NOT NULL,
        author_id uuid REFERENCES users(id) ON DELETE SET NULL,
        body text NOT NULL,
        updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (class_id, session_date),
        FOREIGN KEY (tenant_id, class_id) REFERENCES classes(tenant_id, id) ON DELETE CASCADE)""",
    # Invoices are financial records: deleting a student with invoices is refused (RESTRICT).
    f"""CREATE TABLE invoices (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        student_id uuid NOT NULL,
        period date NOT NULL CHECK (extract(day FROM period) = 1),
        status text NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft', 'sent', 'slip_uploaded', 'paid')),
        due_date date NOT NULL,
        total_satang integer NOT NULL CHECK (total_satang >= 0),
        sent_at timestamptz,
        paid_at timestamptz,
        paid_by uuid REFERENCES users(id) ON DELETE SET NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (tenant_id, id),
        UNIQUE (student_id, period),
        FOREIGN KEY (tenant_id, student_id) REFERENCES students(tenant_id, id) ON DELETE RESTRICT)""",
    "CREATE INDEX ON invoices (tenant_id, period)",
    f"""CREATE TABLE invoice_items (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        invoice_id uuid NOT NULL,
        class_id uuid,
        description text NOT NULL,
        amount_satang integer NOT NULL CHECK (amount_satang >= 0),
        FOREIGN KEY (tenant_id, invoice_id) REFERENCES invoices(tenant_id, id) ON DELETE CASCADE)""",
    "CREATE INDEX ON invoice_items (invoice_id)",
    f"""CREATE TABLE payment_slips (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        {T},
        invoice_id uuid NOT NULL,
        uploaded_by uuid REFERENCES users(id) ON DELETE SET NULL,
        file_path text NOT NULL,
        content_type text NOT NULL,
        uploaded_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (tenant_id, invoice_id) REFERENCES invoices(tenant_id, id) ON DELETE CASCADE)""",
    "CREATE INDEX ON payment_slips (invoice_id)",
    f"""CREATE TABLE audit_log (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        {T},
        actor_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
        action text NOT NULL,
        entity_type text NOT NULL,
        entity_id uuid,
        before jsonb,
        after jsonb,
        created_at timestamptz NOT NULL DEFAULT now())""",
    "CREATE INDEX ON audit_log (tenant_id, created_at DESC)",
]

POLICIES = [
    # FORCE makes RLS apply even to the table owner. The app role is neither owner nor
    # superuser, but FORCE is cheap insurance against misconfiguration.
    *[
        stmt
        for t in ["tenants", *TENANT_TABLES]
        for stmt in (
            f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
        )
    ],
    """CREATE POLICY tenant_isolation ON tenants
       USING (id = app_tenant()) WITH CHECK (id = app_tenant())""",
    *[
        f"""CREATE POLICY tenant_isolation ON {t}
            USING (tenant_id = app_tenant()) WITH CHECK (tenant_id = app_tenant())"""
        for t in TENANT_TABLES
    ],
    # Before a school is chosen (login, school switcher) a user may read their OWN memberships
    # and the schools they belong to. Read-only: writes still need the tenant policy.
    "CREATE POLICY own_memberships ON memberships FOR SELECT USING (user_id = app_user())",
    """CREATE POLICY member_schools ON tenants FOR SELECT
       USING (id IN (SELECT tenant_id FROM memberships WHERE user_id = app_user()))""",
]

GRANTS = [
    f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}",
    f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}",
    f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}",
    f"REVOKE ALL ON alembic_version FROM {APP_ROLE}",
    # The audit log is append-only for the application.
    f"REVOKE UPDATE, DELETE ON audit_log FROM {APP_ROLE}",
]


def upgrade() -> None:
    password = settings.app_db_password.replace("'", "''")
    op.execute(f"""DO $$ BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            CREATE ROLE {APP_ROLE} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{password}';
        END IF;
    END $$""")
    for stmt in SCHEMA + POLICIES + GRANTS:
        op.execute(stmt)


def downgrade() -> None:
    for t in reversed(["users", "tenants", "auth_sessions", "login_attempts", *TENANT_TABLES]):
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS app_tenant(), app_user()")
