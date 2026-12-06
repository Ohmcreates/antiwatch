import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "./App";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("New E-Gov, Audit Intelligence, Satellite & Camera/GPS Pages", () => {
  it("renders LoginPage with 5 role portals, split-screen sign-in, and independent registration", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/login"]}>
        <AppRoutes />
      </MemoryRouter>
    );
    expect(screen.getByRole("tab", { name: /Company \/ Bidder/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Government Department/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Auditor/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Site Engineer/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Administrator/i })).toBeInTheDocument();

    // Click portal card -> split-screen sign-in
    await user.click(screen.getByRole("tab", { name: /Government Department/i }));
    expect(screen.getByRole("button", { name: /Enter Government Department workspace/i })).toBeInTheDocument();

    // Switch to Register view
    await user.click(screen.getByRole("button", { name: "Register Organization" }));
    expect(screen.getByPlaceholderText("Legal Organization / Company Name")).toBeInTheDocument();
  });

  it("renders PublicPortalPage with search and complaint submission", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => [
          {
            project_id: "ODRRP-2026-014",
            name: "Khordha-Begunia Road",
            department: "PWD Odisha",
            district: "Khordha",
            state: "OD",
            road_length_km: 18,
            approved_budget: 240000000,
            status: "under_construction",
            awarded_cost: 238000000,
            verified_progress_pct: 28,
          },
        ],
      })
    );

    render(
      <MemoryRouter initialEntries={["/public"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText("Khordha-Begunia Road")).toBeInTheDocument();
    expect(screen.getByText("Submit Public Complaint / Irregularity Report")).toBeInTheDocument();
  });

  it("renders ContractorDashboardPage and TenderManagementPage when authenticated", async () => {
    localStorage.setItem("pw_token", "test-jwt-token");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/egov/contractor/dashboard")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              company_profile: { org_id: "ORG-1", name: "Eastern Infra", verification_status: "approved" },
              available_tenders: [{ tender_id: "TEND-1", tender_number: "TEND-1", title: "Road Pkg", issuing_dept: "PWD", estimated_value: 1000000, status: "open" }],
              applications: [],
              bids: [],
              contracts: [],
              payments: [],
            }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: async () => ({
            total_published_tenders: 2,
            total_applications: 4,
            total_submitted_bids: 4,
            total_eligible_bidders: 4,
            pending_technical_evaluations: 0,
            pending_financial_evaluations: 0,
            awarded_contracts: 1,
            tenders: [],
          }),
        });
      })
    );

    const { unmount } = render(
      <MemoryRouter initialEntries={["/contractor"]}>
        <AppRoutes />
      </MemoryRouter>
    );
    expect(await screen.findByText("Eastern Infra")).toBeInTheDocument();
    unmount();

    render(
      <MemoryRouter initialEntries={["/tenders"]}>
        <AppRoutes />
      </MemoryRouter>
    );
    expect(await screen.findByText("Tender Management Dashboard")).toBeInTheDocument();
  });

  it("renders AuditIntelligencePage (7 tabs) and SatelliteVerificationPage", async () => {
    localStorage.setItem("pw_token", "test-jwt-token");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/audit-intelligence/dashboard")) {
          return Promise.resolve({ ok: true, json: async () => ({ total_projects: 1, total_tenders: 1 }) });
        }
        if (url.includes("/audit-intelligence/evidence")) {
          return Promise.resolve({ ok: true, json: async () => ({ documents: [], site_photographs: [], satellite_scenes: [] }) });
        }
        if (url.includes("/verification-timeline")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              project_id: "ODRRP-2026-014",
              baseline_status: "AVAILABLE",
              baseline_scene: { provider: "Sentinel-2", acquisition_date: "2026-08-01", resolution_m: 10, cloud_cover_pct: 5, quality_status: "suitable", is_synthetic_fixture: true },
              latest_scene: null,
              site_photographs: [],
              inspections: [],
              discrepancy_alerts: [],
            }),
          });
        }
        return Promise.resolve({ ok: true, json: async () => [] });
      })
    );

    const user = userEvent.setup();
    const { unmount } = render(
      <MemoryRouter initialEntries={["/audit-intelligence"]}>
        <AppRoutes />
      </MemoryRouter>
    );
    expect(await screen.findByRole("tab", { name: "Risk Dashboard" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Bidder Network" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Payment Analysis" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Construction Analysis" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Investigations" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Audit Reports" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Evidence Explorer" })).toBeInTheDocument();
    unmount();

    render(
      <MemoryRouter initialEntries={["/satellite"]}>
        <AppRoutes />
      </MemoryRouter>
    );
    await user.click(screen.getByRole("button", { name: "Load Verification Timeline" }));
    expect(await screen.findByText(/Sentinel-2 · 2026-08-01/)).toBeInTheDocument();
  });

  it("handles FieldCapturePage GPS verification and camera permission workflow", async () => {
    localStorage.setItem("pw_token", "test-jwt-token");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ result_status: "LOCATION_MATCHED", distance_m: 12.5 }),
      })
    );
    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: {
        getCurrentPosition: (cb: PositionCallback) =>
          cb({ coords: { latitude: 20.18, longitude: 85.62, accuracy: 12 } } as GeolocationPosition),
      },
    });

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/field"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    await user.click(screen.getByRole("button", { name: "Refresh GPS" }));
    await user.click(screen.getByRole("button", { name: "Verify Project Location" }));
    await waitFor(() => {
      expect(screen.getByText("LOCATION_MATCHED")).toBeInTheDocument();
    });

    // Camera unavailable fallback message
    await user.click(screen.getByRole("button", { name: "CAPTURE SITE PHOTO" }));
    expect(screen.getByText(/Browser camera access is unavailable/i)).toBeInTheDocument();
  });

  it("renders SettingsAuditPage admin user management, org approvals, and audit logs", async () => {
    localStorage.setItem("pw_token", "test-admin-token");
    localStorage.setItem("pw_role", "admin");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/admin/users")) {
          return Promise.resolve({
            ok: true,
            json: async () => [
              { user_id: "USR-1", email: "c1@infra.in", full_name: "Contractor One", role: "contractor", is_active: true },
            ],
          });
        }
        if (url.includes("/admin/orgs")) {
          return Promise.resolve({
            ok: true,
            json: async () => [
              { org_id: "ORG-1", name: "Eastern Infra", org_type: "contractor", approval_status: "pending" },
            ],
          });
        }
        if (url.includes("/admin/audit-logs")) {
          return Promise.resolve({
            ok: true,
            json: async () => [{ created_at: "2026-12-06", actor_role: "admin", action: "user.login", entity_type: "session", entity_id: "S1" }],
          });
        }
        if (url.includes("/rules")) {
          return Promise.resolve({ ok: true, json: async () => [] });
        }
        return Promise.resolve({ ok: true, json: async () => ({ data_access_logs: [], reviews: [] }) });
      })
    );

    render(
      <MemoryRouter initialEntries={["/settings"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Contractor One \(c1@infra\.in\)/)).toBeInTheDocument();
    expect(screen.getByText(/Eastern Infra/)).toBeInTheDocument();
    expect(screen.getByText(/user\.login/)).toBeInTheDocument();
  });

  it("queues offline photo in FieldCapturePage when navigator.onLine is false and handles storage failure", async () => {
    localStorage.setItem("pw_token", "test-eng-token");
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/field"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    const fileInput = screen.getByLabelText(/Uploaded Evidence Fallback/i);
    const imgFile = new File([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], "offline_site.jpg", { type: "image/jpeg" });
    await user.upload(fileInput, imgFile);
    await user.click(screen.getByRole("button", { name: "Submit Site Evidence" }));

    // In jsdom without IndexedDB, storage failure is handled gracefully without unhandled rejection
    expect(await screen.findByText(/Offline storage failure: IndexedDB unavailable/i)).toBeInTheDocument();
    Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
  });
});
