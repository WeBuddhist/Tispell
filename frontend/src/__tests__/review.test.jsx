// Tests for the ReviewScreen (TICKET 09). The API client is mocked; the screen
// is rendered inside a MemoryRouter at /review?doc=1.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ReviewScreen from "../components/ReviewScreen";

let segmentsData;
const getDocumentSegments = vi.fn();
const submitReview = vi.fn();
const getRecombined = vi.fn();
const fetchExportJsonl = vi.fn();
const downloadText = vi.fn();

vi.mock("../api/client", () => ({
  getDocumentSegments: (...a) => getDocumentSegments(...a),
  submitReview: (...a) => submitReview(...a),
  getRecombined: (...a) => getRecombined(...a),
  fetchExportJsonl: (...a) => fetchExportJsonl(...a),
  downloadText: (...a) => downloadText(...a),
}));

function seg(overrides = {}) {
  return {
    id: 1,
    index: 0,
    original_text: "ཀ  ཁ།",
    tispell_output: "ཀ ཁ།",
    confidence: 0.8,
    model_version: "fake-0",
    my_review: null,
    ...overrides,
  };
}

beforeEach(() => {
  segmentsData = {
    document: { id: 1, title: "Test doc", status: "ready" },
    segments: [seg({ id: 1, index: 0 }), seg({ id: 2, index: 1, original_text: "ག །", tispell_output: "ག།" })],
  };
  getDocumentSegments.mockReset().mockImplementation(() => Promise.resolve(segmentsData));
  submitReview.mockReset().mockImplementation((id, payload) =>
    Promise.resolve({ id: 99, segment_id: id, action: payload.action === "keep" ? "reject" : payload.action,
      final_text: payload.final_text || "", flagged: payload.action === "flag", flag_reason: payload.flag_reason || null })
  );
  getRecombined.mockReset().mockResolvedValue({ document_id: 1, title: "Test doc", text: "corrected" });
  fetchExportJsonl.mockReset().mockResolvedValue('{"segment_id":1}\n');
  downloadText.mockReset();
});

afterEach(() => vi.clearAllMocks());

function renderScreen() {
  return render(
    <MemoryRouter initialEntries={["/review?doc=1"]}>
      <ReviewScreen />
    </MemoryRouter>
  );
}

describe("ReviewScreen", () => {
  it("shows the document, progress, and an inline diff of original vs suggestion", async () => {
    const { container } = renderScreen();
    expect(await screen.findByText("Test doc")).toBeInTheDocument();
    expect(screen.getByText(/Sentence 1 \/ 2/)).toBeInTheDocument();
    // The suggestion is rendered with the changed span highlighted.
    expect(container.querySelector(".diff-ins") || container.querySelector(".diff-del")).toBeTruthy();
  });

  it("accepts the suggestion and auto-advances to the next segment", async () => {
    renderScreen();
    const acceptBtn = await screen.findByRole("button", { name: /accept/i });
    fireEvent.click(acceptBtn);
    await waitFor(() => expect(submitReview).toHaveBeenCalledWith(1, { action: "accept" }));
    expect(await screen.findByText(/Sentence 2 \/ 2/)).toBeInTheDocument();
  });

  it("supports single-key accept (a)", async () => {
    renderScreen();
    await screen.findByText("Test doc");
    fireEvent.keyDown(window, { key: "a" });
    await waitFor(() => expect(submitReview).toHaveBeenCalledWith(1, { action: "accept" }));
  });

  it("keeps the original via the Keep button", async () => {
    renderScreen();
    const keepBtn = await screen.findByRole("button", { name: /keep original/i });
    fireEvent.click(keepBtn);
    await waitFor(() => expect(submitReview).toHaveBeenCalledWith(1, { action: "keep" }));
  });

  it("edits the suggestion and confirms", async () => {
    renderScreen();
    const editBtn = await screen.findByRole("button", { name: /^.*edit$/i });
    fireEvent.click(editBtn);
    const area = await screen.findByRole("textbox");
    fireEvent.change(area, { target: { value: "ཀ་ཁ།" } });
    fireEvent.click(screen.getByRole("button", { name: /confirm edit/i }));
    await waitFor(() =>
      expect(submitReview).toHaveBeenCalledWith(1, { action: "edit", final_text: "ཀ་ཁ།" })
    );
  });

  it("flags with a reason", async () => {
    renderScreen();
    const flagBtn = await screen.findByRole("button", { name: /^.*flag$/i });
    fireEvent.click(flagBtn);
    fireEvent.click(await screen.findByRole("button", { name: /not tibetan/i }));
    await waitFor(() =>
      expect(submitReview).toHaveBeenCalledWith(1, { action: "flag", flag_reason: "not-tibetan" })
    );
  });

  it("can go back to a previous segment", async () => {
    renderScreen();
    const acceptBtn = await screen.findByRole("button", { name: /accept/i });
    fireEvent.click(acceptBtn); // now on segment 2
    expect(await screen.findByText(/Sentence 2 \/ 2/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /previous/i }));
    expect(await screen.findByText(/Sentence 1 \/ 2/)).toBeInTheDocument();
  });

  it("exports the corrected text", async () => {
    renderScreen();
    fireEvent.click(await screen.findByRole("button", { name: /corrected text/i }));
    await waitFor(() => expect(getRecombined).toHaveBeenCalledWith("1"));
    await waitFor(() => expect(downloadText).toHaveBeenCalled());
  });

  it("exports the reviewed data as JSONL", async () => {
    renderScreen();
    fireEvent.click(await screen.findByRole("button", { name: /jsonl/i }));
    await waitFor(() => expect(fetchExportJsonl).toHaveBeenCalledWith("1"));
    await waitFor(() =>
      expect(downloadText).toHaveBeenCalledWith(expect.stringMatching(/\.jsonl$/), expect.any(String), expect.any(String))
    );
  });
});
