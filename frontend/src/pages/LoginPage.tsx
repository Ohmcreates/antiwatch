import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

interface PortalDef {
  num: string;
  id: "contractor" | "dept_officer" | "auditor" | "site_engineer" | "admin";
  label: string;
  subtitle: string;
  description: string;
  heroEyebrow: string;
  heroTitle: string;
  heroItalic: string;
  includes: string[];
  demoEmail?: string;
  demoPassword?: string;
}

const ROLE_PORTALS: PortalDef[] = [
  {
    num: "01",
    id: "contractor",
    label: "Company / Bidder",
    subtitle: "Independent Contractor Account",
    description:
      "Browse open road tenders, check eligibility, submit encrypted bids, and track awarded contracts and payments.",
    heroEyebrow: "INDEPENDENT BIDDING",
    heroTitle: "Fair tenders.",
    heroItalic: "Verified bids.",
    includes: [
      "View open tenders & check company eligibility",
      "Submit encrypted financial & technical bids",
      "Track awarded contracts, milestones & disbursements",
    ],
    demoEmail: "contractor.demo@infra.in",
    demoPassword: "StrongPass!123",
  },
  {
    num: "02",
    id: "dept_officer",
    label: "Government Department",
    subtitle: "PWD / Issuing Authority",
    description:
      "Register road projects, publish tenders, run two-stage evaluations, award contracts, and approve verified invoices.",
    heroEyebrow: "PROCUREMENT AUTHORITY",
    heroTitle: "Public roads.",
    heroItalic: "In good hands.",
    includes: [
      "Create road projects & publish multi-bidder tenders",
      "Review technical & opened financial evaluations",
      "Monitor live bid counts, awards & AI risk alerts",
    ],
    demoEmail: "dept.demo@gov.in",
    demoPassword: "StrongPass!123",
  },
  {
    num: "03",
    id: "auditor",
    label: "Auditor",
    subtitle: "Independent Oversight",
    description:
      "Investigate bidder networks, payment anomalies, satellite timelines, and export 12-section PDF case files.",
    heroEyebrow: "INDEPENDENT REVIEW",
    heroTitle: "Every rupee.",
    heroItalic: "Accounted for.",
    includes: [
      "Access all 7 Audit Intelligence modules",
      "Inspect bidder collusion graphs & payment flags",
      "Manage investigations & export 12-section audit PDFs",
    ],
    demoEmail: "auditor.demo@gov.in",
    demoPassword: "StrongPass!123",
  },
  {
    num: "04",
    id: "site_engineer",
    label: "Site Engineer",
    subtitle: "Field Inspection Wing",
    description:
      "Verify GPS location against approved road corridors, capture live geotagged site photos, and log progress.",
    heroEyebrow: "FIELD VERIFICATION",
    heroTitle: "Ground truth.",
    heroItalic: "Captured live.",
    includes: [
      "Verify GPS coordinates against road corridor geometry",
      "Capture signed live-camera site photographs",
      "Submit verified physical progress & inspection reports",
    ],
    demoEmail: "engineer.demo@gov.in",
    demoPassword: "StrongPass!123",
  },
  {
    num: "05",
    id: "admin",
    label: "Administrator",
    subtitle: "System Governance",
    description:
      "Approve registered departments and contractor companies, tune detection thresholds, and review audit logs.",
    heroEyebrow: "SYSTEM GOVERNANCE",
    heroTitle: "Controlled access.",
    heroItalic: "Full trace.",
    includes: [
      "Verify & approve departments and contractor companies",
      "Configure risk-scoring weights & thresholds",
      "Inspect immutable system audit logs",
    ],
  },
];

export function LoginPage() {
  const navigate = useNavigate();
  const [view, setView] = useState<"choose" | "signin" | "register">("choose");
  const [selectedPortal, setSelectedPortal] = useState<PortalDef>(ROLE_PORTALS[0]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [otp, setOtp] = useState("123456");
  const [status, setStatus] = useState("");

  // Independent registration fields
  const [regRole, setRegRole] = useState<"contractor" | "dept_officer">("contractor");
  const [orgName, setOrgName] = useState("");
  const [fullName, setFullName] = useState("");
  const [registrationNo, setRegistrationNo] = useState("");
  const [panMasked, setPanMasked] = useState("");
  const [gstin, setGstin] = useState("");
  const [address, setAddress] = useState("");
  const [phone, setPhone] = useState("");
  const [contractorClass, setContractorClass] = useState("Class-A");
  const [annualTurnover, setAnnualTurnover] = useState("500000000");

  const handleSelectPortal = (portal: PortalDef) => {
    setSelectedPortal(portal);
    setStatus("");
    setView("signin");
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatus("Signing in...");
    try {
      const res = await fetch(`${API_BASE}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
          email,
          password,
          otp_code: otp,
          portal_role: selectedPortal.id,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setStatus(err.detail ?? "Authentication failed");
        return;
      }
      const data = await res.json();
      localStorage.removeItem("pw_demo_preview");
      localStorage.setItem("pw_token", data.access_token);
      localStorage.setItem("pw_role", data.user.role);
      localStorage.setItem("pw_org_id", data.user.org_id ?? "");
      setStatus(`Signed in as ${data.user.full_name} (${data.user.role})`);
      if (data.user.role === "contractor") navigate("/contractor");
      else if (data.user.role === "dept_officer") navigate("/tenders");
      else if (data.user.role === "auditor") navigate("/audit-intelligence");
      else if (data.user.role === "site_engineer") navigate("/field");
      else navigate("/ledger");
    } catch {
      if (
        selectedPortal.id !== "admin" &&
        selectedPortal.demoEmail &&
        email.trim().toLowerCase() === selectedPortal.demoEmail.toLowerCase() &&
        password === selectedPortal.demoPassword
      ) {
        localStorage.setItem("pw_demo_preview", "true");
        localStorage.setItem("pw_token", "demo-preview-token");
        localStorage.setItem("pw_role", selectedPortal.id);
        localStorage.setItem("pw_org_id", `DEMO-${selectedPortal.id.toUpperCase()}`);
        if (selectedPortal.id === "contractor") navigate("/contractor");
        else if (selectedPortal.id === "dept_officer") navigate("/tenders");
        else if (selectedPortal.id === "auditor") navigate("/audit-intelligence");
        else if (selectedPortal.id === "site_engineer") navigate("/field");
        return;
      }
      setStatus(
        `Backend API unreachable (${API_BASE}). Live ${selectedPortal.label} sign-in requires a running FastAPI backend; public RTI records remain open on the Public Portal.`
      );
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatus("Submitting registration...");
    try {
      const res = await fetch(`${API_BASE}/auth/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email,
          full_name: fullName,
          password,
          role: regRole,
          org_name: orgName,
          org_type: regRole === "contractor" ? "contractor" : "dept",
          dept_type: regRole === "dept_officer" ? "PWD" : undefined,
          registration_no: registrationNo || undefined,
          pan_masked: panMasked || undefined,
          gstin: gstin || undefined,
          address: address || undefined,
          official_phone: phone || undefined,
          contractor_class: regRole === "contractor" ? contractorClass : undefined,
          annual_turnover: regRole === "contractor" ? Number(annualTurnover) || 0 : undefined,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setStatus(err.detail ?? "Registration failed");
        return;
      }
      const data = await res.json();
      setStatus(`Registered ${data.org_id} (${data.approval_status}). You may now sign in.`);
      const targetPortal = ROLE_PORTALS.find((p) => p.id === regRole) ?? ROLE_PORTALS[0];
      setSelectedPortal(targetPortal);
      setView("signin");
    } catch {
      setStatus(
        `Backend API unreachable (${API_BASE}). Organization registration requires a running FastAPI backend.`
      );
    }
  };

  return (
    <div className="min-h-screen bg-[#F7F7F2] px-6 py-8 md:px-12 flex flex-col justify-between">
      {/* Top Editorial Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#e4e2da] pb-4 mb-6">
        <Link to="/" className="flex items-center gap-3 hover:opacity-85 transition-opacity">
          <div className="h-8 w-8 rounded-lg bg-[#101827] text-[#40A982] flex items-center justify-center text-xs font-bold tracking-wider">
            PW
          </div>
          <div>
            <p className="text-xs font-bold tracking-widest uppercase text-[#101827]">Project Watch</p>
            <p className="text-[11px] text-[#64748b]">Monitor · Investigate · Verify</p>
          </div>
        </Link>
        <div className="flex items-center gap-4 text-xs font-medium text-[#57534e]">
          <Link to="/public" className="hover:text-[#141413] transition-colors">
            Public Transparency Portal ↗
          </Link>
          <button
            type="button"
            onClick={() => setView("register")}
            className="hover:text-[#141413] transition-colors"
          >
            Register Organization
          </button>
          <button
            type="button"
            onClick={() => setView("choose")}
            className="rounded-md border border-[#e5e2dc] bg-white px-3 py-1.5 text-[#141413] hover:bg-stone-50"
          >
            Choose your portal
          </button>
        </div>
      </div>

      {/* VIEW 1: 5-CARD EDITORIAL PORTAL SELECTOR */}
      {view === "choose" && (
        <div className="max-w-6xl mx-auto w-full my-auto space-y-8">
          <div className="space-y-2 max-w-2xl">
            <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[#6b7280]">
              One Platform. A Place For Every Role.
            </p>
            <h1 className="font-editorial-serif text-4xl md:text-5xl tracking-tight text-[#101827] leading-[1.08]">
              Welcome to your{" "}
              <span className="italic font-normal text-[#2d8a68] block sm:inline">
                procurement workspace.
              </span>
            </h1>
            <p className="text-sm text-[#57534e] pt-1">
              Choose how you participate in Project Watch. Each portal connects you to the tools and permissions for your role, while public transparency records remain open without login.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4" role="tablist" aria-label="Login portal">
            {ROLE_PORTALS.map((portal) => (
              <button
                key={portal.id}
                type="button"
                role="tab"
                aria-selected={selectedPortal.id === portal.id}
                onClick={() => handleSelectPortal(portal)}
                className="group text-left rounded-xl border border-[#e4e2da] bg-white p-5 flex flex-col justify-between min-h-[250px] transition-all hover:border-[#101827] hover:shadow-md cursor-pointer"
              >
                <div className="space-y-3">
                  <span className="text-xs font-mono-tabular text-[#8a857c]">{portal.num}</span>
                  <div>
                    <h2 className="text-lg font-semibold text-[#141413] leading-snug">{portal.label}</h2>
                    <p className="text-[11px] text-[#78716c] mt-0.5">{portal.subtitle}</p>
                  </div>
                  <p className="text-xs text-[#57534e] leading-relaxed">{portal.description}</p>
                </div>

                <div className="pt-4 mt-4 border-t border-[#ece8df] flex items-center justify-between text-xs font-medium text-[#16203a]">
                  <span>Sign in to your portal</span>
                  <span className="transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5">↗</span>
                </div>
              </button>
            ))}
          </div>

          <div className="rounded-xl border border-[#e4e2da] bg-white p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#40A982]">
                Demo Preview Credentials (Non-Admin Roles Only · OTP: 123456)
              </p>
              <span className="text-[11px] text-[#64748b]">
                Administrator portal has no public demo account · Public RTI (<Link to="/public" className="underline text-[#101827]">/public</Link>) requires no login
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
              {ROLE_PORTALS.filter((p) => p.id !== "admin").map((p) => (
                <div key={p.id} className="rounded-lg border border-[#e4e2da] bg-[#F7F7F2] p-3 space-y-1">
                  <p className="font-semibold text-[#101827]">{p.label}</p>
                  <p className="font-mono-tabular text-[11px] text-[#475569] break-all">{p.demoEmail}</p>
                  <p className="font-mono-tabular text-[11px] text-[#64748b]">Pass: {p.demoPassword}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* VIEW 2: SPLIT-SCREEN FOCUSED SIGN-IN */}
      {view === "signin" && (
        <div className="max-w-5xl mx-auto w-full my-auto grid grid-cols-1 md:grid-cols-12 rounded-2xl overflow-hidden border border-[#cfc9be] bg-white shadow-sm">
          {/* Left Navy Panel */}
          <div className="md:col-span-5 bg-[#101827] text-[#F7F7F2] p-8 flex flex-col justify-between min-h-[460px]">
            <div className="flex items-center justify-between text-[10px] tracking-[0.16em] uppercase text-[#a5b0c7]">
              <span>PW / E-PROCURE</span>
              <span>PORTAL {selectedPortal.num}</span>
            </div>

            <div className="space-y-4 my-8">
              <p className="text-[10px] tracking-[0.18em] uppercase text-[#a5b0c7]">{selectedPortal.heroEyebrow}</p>
              <h2 className="text-3xl md:text-4xl font-bold leading-tight">
                {selectedPortal.heroTitle}
                <span className="block font-serif italic font-normal text-[#e8dfc5]">
                  {selectedPortal.heroItalic}
                </span>
              </h2>
              <p className="text-xs text-[#cbd5e1] leading-relaxed">{selectedPortal.description}</p>
            </div>

            {/* Subtle architectural corridor SVG */}
            <svg viewBox="0 0 280 80" className="w-full h-20 text-[#334155]" fill="none" aria-hidden="true">
              <path d="M10 70 L270 70" stroke="currentColor" strokeWidth="1" />
              <path d="M55 70 L55 32 L140 12 L225 32 L225 70" stroke="currentColor" strokeWidth="1" />
              <path d="M122 70 L122 44 C122 32 158 32 158 44 L158 70" stroke="currentColor" strokeWidth="1" />
              <path d="M75 44 L105 44 M75 56 L105 56 M175 44 L205 44 M175 56 L205 56" stroke="currentColor" strokeWidth="1" />
            </svg>
          </div>

          {/* Right Cream Sign-In Form */}
          <div className="md:col-span-7 p-8 md:p-10 flex flex-col justify-between bg-[#fcfbf8]">
            <div>
              <button
                type="button"
                onClick={() => setView("choose")}
                className="text-xs text-[#78716c] hover:text-[#141413] mb-6 inline-block"
              >
                ← All sign-in portals
              </button>

              <p className="text-[11px] uppercase tracking-wider text-[#78716c]">{selectedPortal.subtitle}</p>
              <h2 className="text-3xl font-bold text-[#141413] mt-1">
                {selectedPortal.label}{" "}
                <span className="font-serif italic font-normal text-[#16203a]">sign in.</span>
              </h2>
              <p className="text-xs text-[#57534e] mt-1 mb-6">
                Company and authority scope is resolved server-side from your credentials.
              </p>

              <form onSubmit={handleLogin} className="space-y-4">
                <div>
                  <label htmlFor="login-email" className="block text-xs font-medium text-[#44403c] mb-1">
                    Official Email
                  </label>
                  <input
                    id="login-email"
                    type="email"
                    required
                    placeholder="Enter your official email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full rounded-sm border border-[#e2ded5] bg-white px-3 py-2.5 text-sm focus:border-[#16203a] focus:outline-none"
                  />
                </div>

                <div>
                  <label htmlFor="login-password" className="block text-xs font-medium text-[#44403c] mb-1">
                    Password
                  </label>
                  <div className="relative">
                    <input
                      id="login-password"
                      type={showPassword ? "text" : "password"}
                      required
                      placeholder="Enter your password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      className="w-full rounded-sm border border-[#e2ded5] bg-white px-3 py-2.5 pr-14 text-sm focus:border-[#16203a] focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((v) => !v)}
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-[#78716c] hover:text-[#141413]"
                    >
                      {showPassword ? "Hide" : "Show"}
                    </button>
                  </div>
                </div>

                <div>
                  <label htmlFor="login-otp" className="block text-xs font-medium text-[#44403c] mb-1">
                    MFA / OTP Code (6 digits)
                  </label>
                  <input
                    id="login-otp"
                    type="text"
                    maxLength={6}
                    value={otp}
                    onChange={(e) => setOtp(e.target.value)}
                    className="w-full rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm font-mono-tabular focus:border-[#16203a] focus:outline-none"
                  />
                </div>

                <button
                  type="submit"
                  className="w-full rounded-sm bg-[#273366] hover:bg-[#1e2750] px-4 py-3 text-xs font-semibold text-white flex items-center justify-between transition-colors"
                >
                  <span>Enter {selectedPortal.label} workspace</span>
                  <span>↗</span>
                </button>
                {selectedPortal.demoEmail && selectedPortal.demoPassword && (
                  <button
                    type="button"
                    onClick={() => {
                      setEmail(selectedPortal.demoEmail!);
                      setPassword(selectedPortal.demoPassword!);
                      setOtp("123456");
                    }}
                    className="w-full rounded-sm border border-[#e2ded5] bg-[#F7F7F2] hover:bg-[#e8e6de] px-4 py-2 text-xs font-medium text-[#101827] transition-colors cursor-pointer"
                  >
                    Fill demo ID &amp; password ({selectedPortal.demoEmail})
                  </button>
                )}
                {status && (
                  <div
                    role="alert"
                    className="rounded-lg border border-[#D65A5A]/40 bg-[#D65A5A]/10 px-3.5 py-2.5 text-xs text-[#7f1d1d] space-y-1.5"
                  >
                    <p>{status}</p>
                    {status.includes("unreachable") && (
                      <Link
                        to="/public"
                        className="inline-block font-semibold text-[#101827] underline underline-offset-2"
                      >
                        Explore Public RTI Portal →
                      </Link>
                    )}
                  </div>
                )}
              </form>
            </div>

            <div className="mt-6 pt-4 border-t border-[#ece8df] space-y-2">
              <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#8a857c]">
                Your Access Includes
              </p>
              <ul className="space-y-1 text-xs text-[#57534e]">
                {selectedPortal.includes.map((item) => (
                  <li key={item} className="flex items-center gap-2">
                    <span className="text-[#8a857c]">↗</span>
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}

      {/* VIEW 3: INDEPENDENT ORGANIZATION REGISTRATION */}
      {view === "register" && (
        <div className="max-w-2xl mx-auto w-full my-auto rounded-sm border border-[#e2ded5] bg-[#fcfbf8] p-8 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-[11px] uppercase tracking-wider text-[#78716c]">Independent Onboarding</p>
              <h2 className="text-2xl font-bold text-[#141413]">Register Organization</h2>
            </div>
            <button type="button" onClick={() => setView("choose")} className="text-xs text-[#78716c] hover:text-[#141413]">
              ← Back to portals
            </button>
          </div>

          <form onSubmit={handleRegister} className="space-y-3">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setRegRole("contractor")}
                className={`flex-1 rounded-sm px-3 py-2 text-xs font-medium border ${
                  regRole === "contractor" ? "bg-[#16203a] text-white border-[#16203a]" : "bg-white text-[#57534e] border-[#e2ded5]"
                }`}
              >
                Company / Contractor
              </button>
              <button
                type="button"
                onClick={() => setRegRole("dept_officer")}
                className={`flex-1 rounded-sm px-3 py-2 text-xs font-medium border ${
                  regRole === "dept_officer" ? "bg-[#16203a] text-white border-[#16203a]" : "bg-white text-[#57534e] border-[#e2ded5]"
                }`}
              >
                Government Department
              </button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input type="text" required placeholder="Legal Organization / Company Name" value={orgName} onChange={(e) => setOrgName(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
              <input type="text" required placeholder="Authorized Representative Name" value={fullName} onChange={(e) => setFullName(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
              <input type="email" required placeholder="Official Email" value={email} onChange={(e) => setEmail(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
              <input type="password" required minLength={8} placeholder="Password (min 8 chars)" value={password} onChange={(e) => setPassword(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
              <input type="text" required placeholder="Business Registration / CIN" value={registrationNo} onChange={(e) => setRegistrationNo(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
              <input type="text" placeholder="PAN (e.g. AAACE1234F)" value={panMasked} onChange={(e) => setPanMasked(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
              <input type="text" placeholder="GSTIN" value={gstin} onChange={(e) => setGstin(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
              <input type="text" placeholder="Official Phone" value={phone} onChange={(e) => setPhone(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
            </div>
            <input type="text" placeholder="Registered Address" value={address} onChange={(e) => setAddress(e.target.value)} className="w-full rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
            {regRole === "contractor" && (
              <div className="grid grid-cols-2 gap-3">
                <input type="text" placeholder="Contractor Class (e.g. Class-A)" value={contractorClass} onChange={(e) => setContractorClass(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
                <input type="number" placeholder="Annual Turnover (INR)" value={annualTurnover} onChange={(e) => setAnnualTurnover(e.target.value)} className="rounded-sm border border-[#e2ded5] bg-white px-3 py-2 text-sm" />
              </div>
            )}
            <button type="submit" className="w-full rounded-sm bg-[#273366] hover:bg-[#1e2750] px-4 py-2.5 text-xs font-semibold text-white">
              Register Independent Organization ↗
            </button>
            {status && <p className="text-xs text-[#57534e]">{status}</p>}
          </form>
        </div>
      )}

      {/* Footer Note */}
      <div className="border-t border-[#e5e2dc] pt-4 mt-8 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#78716c]">
        <span>CONTROLLED ACCESS · Every identity has a defined scope. Public transparency records remain open without login.</span>
        <Link to="/public" className="font-medium text-[#16203a] hover:underline">
          View Public Portal ↗
        </Link>
      </div>
    </div>
  );
}
