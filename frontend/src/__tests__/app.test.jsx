// Tests for the TiSpell homepage (TICKET 10) plus the auth-gate routing it
// inherits from the skeleton (TICKET 08). The API client is mocked so no
// backend is needed.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

// Mutable mock state the tests set before rendering.
let meResult;
let devEmail;
let poolDocs;
const claimDocument = vi.fn();
const releaseDocument = vi.fn();

vi.mock("../api/client", () => ({
  getMe: () => Promise.resolve(meResult),
  getDevEmail: () => devEmail,
  setDevEmail: (e) => { devEmail = e; },
  loginUrl: () => "/login",
  logoutUrl: () => "/logout",
  getPool: () => Promise.resolve(poolDocs),
  claimDocument: (...args) => claimDocument(...args),
  releaseDocument: (...args) => releaseDocument(...args),
  fetchExportAllJsonl: () => Promise.resolve(""),
  downloadText: () => {},
}));

function doc(overrides = {}) {
  return {
    id: 1,
    title: "Untitled",
    status: "ready",
    total_segments: 10,
    reviewed_segments: 0,
    available: true,
    claimed: false,
    claimed_by_me: false,
    claimed_by: null,
    claimed_at: null,
    ...overrides,
  };
}

const annotator = {
  ok: true,
  user: {
    id: 1,
    email: "sonam.dolma@example.com",
    role: "annotator",
    is_admin: false,
    reliability_score: 0,
    auth0_enabled: false,
  },
};

beforeEach(() => {
  window.history.pushState({}, "", "/");
  poolDocs = [];
  claimDocument.mockReset().mockResolvedValue({ document_id: 1, claimed_by_me: true });
  releaseDocument.mockReset().mockResolvedValue({ document_id: 1, released: true });
});
afterEach(() => {
  vi.clearAllMocks();
});

describe("TiSpell homepage", () => {
  it("greets the signed-in user by name", async () => {
    devEmail = annotator.user.email;
    meResult = annotator;

    render(<App />);

    expect(await screen.findByText(/welcome back, sonam dolma/i)).toBeInTheDocument();
    expect(screen.getByText("sonam.dolma@example.com")).toBeInTheDocument();
  });

  it("lists claimed documents under My work with progress, and the rest in the pool", async () => {
    devEmail = annotator.user.email;
    meResult = annotator;
    poolDocs = [
      doc({ id: 1, title: "Mani Kabum vol. 1", reviewed_segments: 4, total_segments: 10,
            available: false, claimed: true, claimed_by_me: true, claimed_at: "2026-12-09T10:00:00Z" }),
      doc({ id: 2, title: "Lamrim Chenmo", available: true, claimed: false }),
    ];

    render(<App />);

    const myWork = (await screen.findByLabelText("my-work"));
    expect(within(myWork).getByText("Mani Kabum vol. 1")).toBeInTheDocument();
    expect(within(myWork).getByText(/4 \/ 10 segments reviewed/)).toBeInTheDocument();

    const pool = screen.getByLabelText("pool");
    expect(within(pool).getByText("Lamrim Chenmo")).toBeInTheDocument();
  });

  it("offers to continue the most recent in-progress document", async () => {
    devEmail = annotator.user.email;
    meResult = annotator;
    poolDocs = [
      doc({ id: 1, title: "Older doc", reviewed_segments: 2, total_segments: 10,
            claimed: true, claimed_by_me: true, available: false, claimed_at: "2026-12-01T10:00:00Z" }),
      doc({ id: 2, title: "Newer doc", reviewed_segments: 1, total_segments: 10,
            claimed: true, claimed_by_me: true, available: false, claimed_at: "2026-12-09T10:00:00Z" }),
    ];

    render(<App />);

    const resume = await screen.findByLabelText("continue");
    expect(within(resume).getByText("Newer doc")).toBeInTheDocument();
    expect(within(resume).getByRole("button", { name: /resume review/i })).toBeInTheDocument();
  });

  it("claims a document from the pool", async () => {
    devEmail = annotator.user.email;
    meResult = annotator;
    poolDocs = [doc({ id: 7, title: "Fresh doc", available: true, claimed: false })];

    render(<App />);

    const claimBtn = await screen.findByRole("button", { name: /start reviewing/i });
    fireEvent.click(claimBtn);

    await waitFor(() => expect(claimDocument).toHaveBeenCalledWith(7));
  });

  it("shows an empty pool message when nothing is available", async () => {
    devEmail = annotator.user.email;
    meResult = annotator;
    poolDocs = [];

    render(<App />);

    expect(await screen.findByText(/no documents yet/i)).toBeInTheDocument();
    expect(screen.getByText(/nothing in progress yet/i)).toBeInTheDocument();
  });
});

describe("auth gate", () => {
  it("routes an anonymous user to the login screen (dev mode, no identity chosen)", async () => {
    devEmail = null;
    meResult = {
      ok: true,
      user: { id: 1, email: "dev@local", role: "annotator", is_admin: false,
              reliability_score: 0, auth0_enabled: false },
    };

    render(<App />);

    expect(await screen.findByLabelText(/sign in as/i)).toBeInTheDocument();
    expect(screen.queryByText(/welcome back/i)).not.toBeInTheDocument();
  });

  it("routes an anonymous user to login in Auth0 mode (401)", async () => {
    devEmail = null;
    meResult = { ok: false, status: 401 };

    render(<App />);

    expect(await screen.findByRole("button", { name: /log in with auth0/i })).toBeInTheDocument();
  });
});
