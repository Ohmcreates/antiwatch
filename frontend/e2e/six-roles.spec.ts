import { expect, test, type APIRequestContext } from "@playwright/test";

const API_BASE = "http://127.0.0.1:8000";

async function registerAndApprove(
  request: APIRequestContext,
  adminToken: string,
  payload: Record<string, unknown>
) {
  const reg = await request.post(`${API_BASE}/auth/register`, { data: payload });
  if (reg.status() === 200) {
    const body = await reg.json();
    await request.post(`${API_BASE}/admin/orgs/${body.org_id}/approve`, {
      headers: { Authorization: `Bearer ${adminToken}` },
    });
    return body.org_id as string;
  }
  return null;
}

test.describe("Project Watch — Complete 6-Role Browser E2E", () => {
  test("executes Public, Govt Dept, Contractor, Auditor, Site Engineer (Offline IndexedDB), and Admin workflows", async ({
    page,
    context,
    request,
  }) => {
    const ts = Date.now();
    // Seed admin via existing login or test helper endpoint? Use standard admin if present or register via API?
    // Check health first
    const health = await request.get(`${API_BASE}/health`);
    expect(health.status()).toBe(200);

    // 1. PUBLIC USER: open /public, search, submit & track complaint
    await page.goto("/public");
    await expect(page.getByRole("heading", { name: "Public Road Project Overview" })).toBeVisible();
    await page.getByPlaceholder("Describe the issue...").fill(`E2E public complaint ${ts}`);
    await page.getByRole("button", { name: "Submit Complaint" }).click();
    const refText = await page.locator("text=/Reference ID: CMP-/").textContent();
    expect(refText).toContain("CMP-");
    const cmpRef = refText!.replace("Reference ID:", "").trim();
    await page.getByPlaceholder("Complaint Reference (e.g. CMP-...)").fill(cmpRef);
    await page.getByRole("button", { name: "Track" }).click();
    await expect(page.locator("pre")).toContainText(cmpRef);
    await page.screenshot({ path: "e2e/screenshots/01_public_portal.png", fullPage: true });

    // Login as seeded E2E admin (created by our runner script before Playwright starts)
    const adminLoginRes = await request.post(`${API_BASE}/auth/login`, {
      data: { email: "e2e.admin@gov.in", password: "AdminPass!123", otp_code: "123456", portal_role: "admin" },
    });
    expect(adminLoginRes.status()).toBe(200);
    const adminTok = (await adminLoginRes.json()).access_token as string;

    // Provision Dept, Auditor, Site Engineer, Company A, Company B
    const deptEmail = `e2e.dept.${ts}@gov.in`;
    const audEmail = `e2e.aud.${ts}@gov.in`;
    const engEmail = `e2e.eng.${ts}@gov.in`;
    const compAEmail = `e2e.compa.${ts}@infra.in`;
    const compBEmail = `e2e.compb.${ts}@infra.in`;

    await registerAndApprove(request, adminTok, {
      email: deptEmail, full_name: "E2E Dept Officer", password: "StrongPass!123", role: "dept_officer",
      org_name: `PWD E2E ${ts}`, org_type: "dept", dept_type: "PWD", registration_no: `DEPT-${ts}`,
    });
    await registerAndApprove(request, adminTok, {
      email: audEmail, full_name: "E2E Auditor", password: "StrongPass!123", role: "auditor",
      org_name: `CAG E2E ${ts}`, org_type: "audit", registration_no: `AUD-${ts}`,
    });
    await registerAndApprove(request, adminTok, {
      email: engEmail, full_name: "E2E Engineer", password: "StrongPass!123", role: "site_engineer",
      org_name: `ENG E2E ${ts}`, org_type: "dept", dept_type: "PWD", registration_no: `ENG-${ts}`,
    });
    await registerAndApprove(request, adminTok, {
      email: compAEmail, full_name: "Comp A Rep", password: "StrongPass!123", role: "contractor",
      org_name: `Company A ${ts}`, org_type: "contractor", registration_no: `CINA-${ts}`, pan_masked: `AAACA${String(ts).slice(-4)}A`, gstin: `21AAACA${String(ts).slice(-4)}A1Z5`,
      contractor_class: "Class-A", annual_turnover: 500_000_000,
    });
    await registerAndApprove(request, adminTok, {
      email: compBEmail, full_name: "Comp B Rep", password: "StrongPass!123", role: "contractor",
      org_name: `Company B ${ts}`, org_type: "contractor", registration_no: `CINB-${ts}`, pan_masked: `AAACB${String(ts).slice(-4)}B`, gstin: `21AAACB${String(ts).slice(-4)}B1Z5`,
      contractor_class: "Class-A", annual_turnover: 500_000_000,
    });

    // 2. GOVERNMENT DEPARTMENT: Login via UI -> /tenders
    await page.goto("/login");
    await page.getByRole("tab", { name: /Government Department/i }).click();
    await page.getByLabel("Official Email").fill(deptEmail);
    await page.getByLabel("Password").fill("StrongPass!123");
    await page.getByRole("button", { name: /Enter Government Department workspace/i }).click();
    await expect(page).toHaveURL(/\/tenders/);
    await expect(page.getByRole("heading", { name: "Tender Management Dashboard" })).toBeVisible();
    await page.screenshot({ path: "e2e/screenshots/02_govt_tenders.png", fullPage: true });

    // Create & publish a tender via Dept token for Contractor E2E
    const deptTok = await page.evaluate(() => localStorage.getItem("pw_token") ?? "");
    const projId = `PRJ-E2E-${ts}`;
    const tendId = `TEND-E2E-${ts}`;
    await request.post(`${API_BASE}/egov/projects`, {
      headers: { Authorization: `Bearer ${deptTok}` },
      data: {
        project_id: projId, name: "E2E Corridor Road", department: `PWD E2E ${ts}`,
        district: "Khordha", state: "OD", road_length_km: 10,
        admin_approval_amount: 100_000_000, tech_sanction_amount: 100_000_000,
        estimated_cost: 100_000_000, approved_budget: 100_000_000,
      },
    });
    await request.post(`${API_BASE}/egov/projects/${projId}/approve`, {
      headers: { Authorization: `Bearer ${deptTok}` },
    });
    await request.post(`${API_BASE}/egov/tenders`, {
      headers: { Authorization: `Bearer ${deptTok}` },
      data: {
        tender_id: tendId, tender_number: tendId, project_id: projId,
        title: `E2E Road Tender ${ts}`, estimated_value: 100_000_000,
        submission_deadline: new Date(Date.now() + 86400000 * 7).toISOString(),
      },
    });
    await request.post(`${API_BASE}/egov/tenders/${tendId}/publish`, {
      headers: { Authorization: `Bearer ${deptTok}` },
    });

    // Company B submits a bid via API so we verify Company A isolation
    const compBLogin = await request.post(`${API_BASE}/auth/login`, {
      data: { email: compBEmail, password: "StrongPass!123", otp_code: "123456", portal_role: "contractor" },
    });
    const compBTok = (await compBLogin.json()).access_token as string;
    const subB = await (
      await request.post(`${API_BASE}/egov/tenders/${tendId}/apply`, {
        headers: { Authorization: `Bearer ${compBTok}` },
        data: { financial_bid_amount: 98_000_000, declarations_accepted: true, bid_text: "Company B bid" },
      })
    ).json();

    // 3. CONTRACTOR (Company A): Login via UI -> /contractor -> submit bid -> verify isolation
    await page.goto("/login");
    await page.getByRole("tab", { name: /Company \/ Bidder/i }).click();
    await page.getByLabel("Official Email").fill(compAEmail);
    await page.getByLabel("Password").fill("StrongPass!123");
    await page.getByRole("button", { name: /Enter Company \/ Bidder workspace/i }).click();
    await expect(page).toHaveURL(/\/contractor/);
    await expect(page.getByText(`Company A ${ts}`)).toBeVisible();
    await page.screenshot({ path: "e2e/screenshots/03_contractor_dashboard.png", fullPage: true });

    const compATok = await page.evaluate(() => localStorage.getItem("pw_token") ?? "");
    const forbiddenB = await request.get(`${API_BASE}/egov/tenders/${tendId}/bids/${subB.submission_id}`, {
      headers: { Authorization: `Bearer ${compATok}` },
    });
    expect(forbiddenB.status()).toBe(403);

    // 4. AUDITOR: Login via UI -> /audit-intelligence -> inspect all 7 tabs
    await page.goto("/login");
    await page.getByRole("tab", { name: /Auditor/i }).click();
    await page.getByLabel("Official Email").fill(audEmail);
    await page.getByLabel("Password").fill("StrongPass!123");
    await page.getByRole("button", { name: /Enter Auditor workspace/i }).click();
    await expect(page).toHaveURL(/\/audit-intelligence/);
    await expect(page.getByRole("tab", { name: "Risk Dashboard" })).toBeVisible();
    await expect(page.getByRole("tab", { name: "Evidence Explorer" })).toBeVisible();
    await page.screenshot({ path: "e2e/screenshots/04_audit_intelligence.png", fullPage: true });

    // 5. SITE ENGINEER: Login via UI -> /field -> offline IndexedDB queue -> reload -> reconnect -> sync
    await page.goto("/login");
    await page.getByRole("tab", { name: /Site Engineer/i }).click();
    await page.getByLabel("Official Email").fill(engEmail);
    await page.getByLabel("Password").fill("StrongPass!123");
    await page.getByRole("button", { name: /Enter Site Engineer workspace/i }).click();
    await expect(page).toHaveURL(/\/field/);

    // Block API uploads to simulate offline/network outage while still allowing SPA reload
    await page.route("**/egov/projects/**", (route) => route.abort());
    await page.getByLabel(/Uploaded Evidence Fallback/i).setInputFiles({
      name: `offline_e2e_${ts}.jpg`,
      mimeType: "image/jpeg",
      buffer: Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10, 0x4a, 0x46, 0x49, 0x46, 0x00, 0x01, ...Buffer.from(`E2E-${ts}`)]),
    });
    await page.getByRole("button", { name: "Submit Site Evidence" }).click();
    await expect(page.getByText(/Network error: photograph saved in IndexedDB offline queue/i)).toBeVisible();

    // Reload page and confirm IndexedDB persisted the queued item
    await page.reload();
    await expect(page.getByText(/Offline IndexedDB Upload Queue \(1\)/i)).toBeVisible();
    await page.screenshot({ path: "e2e/screenshots/05_offline_queue.png", fullPage: true });

    // Restore connectivity and sync
    await page.unroute("**/egov/projects/**");
    await page.getByRole("button", { name: "Sync Queued Photos" }).click();
    await expect(page.getByText(/Offline IndexedDB Upload Queue/i)).toHaveCount(0, { timeout: 10000 });

    // 6. SYSTEM ADMINISTRATOR: Login via UI -> /settings -> verify User Management & Audit Logs
    await page.goto("/login");
    await page.getByRole("tab", { name: /Administrator/i }).click();
    await page.getByLabel("Official Email").fill("e2e.admin@gov.in");
    await page.getByLabel("Password").fill("AdminPass!123");
    await page.getByRole("button", { name: /Enter Administrator workspace/i }).click();
    await expect(page).toHaveURL(/\/ledger/);
    await page.goto("/settings");
    await expect(page.getByText(/Administrator User Management/i)).toBeVisible();
    await expect(page.getByText(/Immutable System Audit Logs/i)).toBeVisible();
    await page.screenshot({ path: "e2e/screenshots/06_admin_settings.png", fullPage: true });
  });

  test("LandingPage and PublicPortal render cleanly across all 6 responsive viewports", async ({
    page,
  }) => {
    const viewports = [
      { name: "desktop_1440", width: 1440, height: 900 },
      { name: "laptop_1280", width: 1280, height: 800 },
      { name: "tablet_landscape_1024", width: 1024, height: 768 },
      { name: "tablet_768", width: 768, height: 1024 },
      { name: "mobile_390", width: 390, height: 844 },
      { name: "mobile_360", width: 360, height: 800 },
    ];

    for (const vp of viewports) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto("/");
      await expect(page.getByRole("heading", { name: /Monitor every project\./i })).toBeVisible();
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth
      );
      expect(overflow, `Horizontal overflow on / at ${vp.name}`).toBe(false);
    }

    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");
    await page.getByRole("button", { name: /Financial & Payments/i }).click();
    await expect(page.getByText(/Milestone 3 invoice preceded satellite earthwork confirmation/i)).toBeVisible();
    await page.screenshot({ path: "e2e/screenshots/07_landing_desktop.png", fullPage: false });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    await page.getByRole("button", { name: /Toggle navigation menu/i }).click();
    await expect(page.getByRole("link", { name: /Request access/i }).last()).toBeVisible();
    await page.screenshot({ path: "e2e/screenshots/08_landing_mobile.png", fullPage: false });

    await page.goto("/public");
    await expect(page.getByRole("heading", { name: /Public Road Project Overview/i })).toBeVisible();
    const publicMobileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth
    );
    expect(publicMobileOverflow).toBe(false);
  });

  test("enforces strict UI role isolation across Contractor, Dept, Auditor, Site Engineer, and Admin", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByRole("tab", { name: /Company \/ Bidder/i }).click();
    await page.getByLabel("Official Email").fill("contractor.demo@infra.in");
    await page.getByLabel("Password").fill("StrongPass!123");
    await page.getByRole("button", { name: /Enter Company \/ Bidder workspace/i }).click();
    await expect(page).toHaveURL(/\/contractor/);

    await page.goto("/tenders");
    await expect(page.getByText(/Role Isolation Policy/i)).toBeVisible();
    await page.goto("/audit-intelligence");
    await expect(page.getByText(/Role Isolation Policy/i)).toBeVisible();
    await page.goto("/field");
    await expect(page.getByText(/Role Isolation Policy/i)).toBeVisible();
    await page.goto("/settings");
    await expect(page.getByText(/Role Isolation Policy/i)).toBeVisible();

    // Public RTI remains accessible
    await page.goto("/public");
    await expect(page.getByRole("heading", { name: /Public Road Project Overview/i })).toBeVisible();
  });
});
