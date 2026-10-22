import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { Me } from "./api";

const schoolA = { id: "a", name: "Sukhumvit Tutoring Center", role: "teacher" as const };
const schoolB = { id: "b", name: "Chiang Mai Bright Kids", role: "parent" as const };
const me = (active: Me["active_school"]): Me => ({
  user: { id: "u1", email: "ploy@example.com", full_name: "Kru Ploy" },
  active_school: active,
  schools: [schoolA, schoolB],
});

/** Fake API: answers by "METHOD /path", 401 for /auth/me while logged out. */
function mockApi() {
  let session: Me | null = null;
  const json = (status: number, body: unknown) =>
    new Response(status === 204 ? null : JSON.stringify(body), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace("/api/v1", "").split("?")[0];
      const key = `${init?.method ?? "GET"} ${path}`;
      if (key === "GET /auth/me")
        return session ? json(200, session) : json(401, { error: { code: "unauthorized", message: "Please log in" } });
      if (key === "POST /auth/login") return json(200, (session = me(schoolA)));
      if (key === "POST /auth/logout") return json(204, (session = null));
      if (key === "POST /auth/switch-school") return json(200, (session = me(schoolB)));
      if (path.startsWith("/schedule")) return json(200, []);
      return json(200, { items: [], total: 0, limit: 50, offset: 0 });
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("session changes update the whole app", () => {
  it("logs in, switches school, and logs out", async () => {
    mockApi();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "ploy@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "demo1234" } });
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByRole("button", { name: "Log out" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "My classes" })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("School"), { target: { value: "b" } });
    expect(await screen.findByRole("link", { name: "My children" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "My classes" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Log out" }));
    expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
  });
});
