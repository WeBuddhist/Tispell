// Smoke check for TICKET 08 (acceptance criterion 5):
//   1. A logged-in user's identity (email + role) renders.
//   2. An anonymous user is routed to the login screen.
// The API client is mocked so the test needs no running backend.
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

// Mutable mock state the tests set before rendering.
let meResult;
let devEmail;

vi.mock("../api/client", () => ({
  getMe: () => Promise.resolve(meResult),
  getDevEmail: () => devEmail,
  setDevEmail: (e) => { devEmail = e; },
  loginUrl: () => "/login",
  logoutUrl: () => "/logout",
}));

beforeEach(() => {
  window.history.pushState({}, "", "/");
});
afterEach(() => {
  vi.clearAllMocks();
});

describe("TiSpell app skeleton", () => {
  it("renders the logged-in user's identity (dev mode)", async () => {
    devEmail = "annotator@example.com";
    meResult = {
      ok: true,
      user: {
        id: 1,
        email: "annotator@example.com",
        role: "annotator",
        is_admin: false,
        reliability_score: 0,
        auth0_enabled: false,
      },
    };

    render(<App />);

    expect(await screen.findByTestId("me-email")).toHaveTextContent("annotator@example.com");
    expect(screen.getByTestId("me-role")).toHaveTextContent("annotator");
  });

  it("routes an anonymous user to the login screen (dev mode, no identity chosen)", async () => {
    devEmail = null;
    // Backend returns dev@local by default, but with no chosen identity the app
    // treats the visitor as anonymous.
    meResult = {
      ok: true,
      user: {
        id: 1,
        email: "dev@local",
        role: "annotator",
        is_admin: false,
        reliability_score: 0,
        auth0_enabled: false,
      },
    };

    render(<App />);

    expect(await screen.findByLabelText(/sign in as/i)).toBeInTheDocument();
    expect(screen.queryByTestId("me-email")).not.toBeInTheDocument();
  });

  it("routes an anonymous user to login in Auth0 mode (401)", async () => {
    devEmail = null;
    meResult = { ok: false, status: 401 };

    render(<App />);

    expect(await screen.findByRole("button", { name: /log in with auth0/i })).toBeInTheDocument();
  });
});
