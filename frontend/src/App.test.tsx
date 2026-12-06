import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "./App";

describe("Project Watch Frontend Navigation & Audit Pages", () => {
  it("renders LandingPage at / with project explanation, interactive preview, and sign-in link", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppRoutes />
      </MemoryRouter>
    );
    expect(screen.getByRole("heading", { name: /Monitor every project\./i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Financial & Payments/i }));
    expect(screen.getByText(/Milestone 3 invoice preceded satellite earthwork confirmation/i)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Sign in to Workspace/i })[0]).toHaveAttribute("href", "/login");
  });

  it("renders Risk Ledger, navigates to Contract Detail with breadcrumbs and disclaimer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new Error("Offline test fallback"))
    );

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/ledger"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(screen.getByText("PMGSY Contract Risk Ledger")).toBeInTheDocument();
    const contractLink = await screen.findByRole("link", { name: "PMGSY-UP-031" });
    await user.click(contractLink);

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "PMGSY-UP-031" })).toBeInTheDocument();
    });
    expect(screen.getAllByText(/This score is a lead for audit, not evidence of wrongdoing\./).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole("navigation", { name: "Breadcrumb" })).toHaveTextContent("PMGSY-UP-031");

    vi.unstubAllGlobals();
  });

  it("navigates to Methodology page and shows synthetic_only disclosure", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/ledger"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    await user.click(screen.getByRole("link", { name: "Methodology" }));
    expect(screen.getByRole("heading", { name: "Methodology & Limitations" })).toBeInTheDocument();
    expect(screen.getByText(/synthetic_only/i)).toBeInTheDocument();
  });
});
