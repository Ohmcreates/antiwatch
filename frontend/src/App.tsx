import { useCallback, useState, type ReactNode } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Layout } from "./components/Layout";
import { AuditIntelligencePage } from "./pages/AuditIntelligencePage";
import { BidderNetworkPage } from "./pages/BidderNetworkPage";
import { ContractorDashboardPage } from "./pages/ContractorDashboardPage";
import { ContractDetailPage } from "./pages/ContractDetailPage";
import { CorridorMapPage } from "./pages/CorridorMapPage";
import { FieldCapturePage } from "./pages/FieldCapturePage";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { MethodologyPage } from "./pages/MethodologyPage";
import { PublicPortalPage } from "./pages/PublicPortalPage";
import { RiskLedgerPage } from "./pages/RiskLedgerPage";
import { SatelliteVerificationPage } from "./pages/SatelliteVerificationPage";
import { SettingsAuditPage } from "./pages/SettingsAuditPage";
import { TenderManagementPage } from "./pages/TenderManagementPage";

const ROLE_HOME: Record<string, string> = {
  contractor: "/contractor",
  dept_officer: "/tenders",
  auditor: "/audit-intelligence",
  site_engineer: "/field",
  admin: "/settings",
};

function RoleGuard({
  allowedRoles,
  children,
}: {
  allowedRoles: string[];
  children: ReactNode;
}) {
  const activeRole =
    typeof window !== "undefined" ? localStorage.getItem("pw_role") : null;

  if (activeRole && !allowedRoles.includes(activeRole)) {
    const home = ROLE_HOME[activeRole] ?? "/public";
    return (
      <div className="pw-card p-8 max-w-xl mx-auto my-8 space-y-4 border-l-4 border-l-[#D65A5A]">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#D65A5A]">
          Role Isolation Policy
        </p>
        <h1 className="font-editorial-serif text-3xl text-[#101827]">
          Access Restricted
        </h1>
        <p className="text-sm text-[#475569] leading-relaxed">
          Your active session (<span className="font-mono-tabular font-semibold text-[#101827]">{activeRole}</span>) is
          isolated to its designated workspace and cannot view or access other role portals.
          Public RTI disclosures remain available on the Public Portal.
        </p>
        <div className="flex flex-wrap gap-3 pt-2">
          <Link to={home} className="btn-primary">
            Return to my workspace
          </Link>
          <Link to="/public" className="btn-secondary">
            Open Public RTI Portal
          </Link>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}

export function AppRoutes() {
  const [offline, setOffline] = useState(false);
  const handleOfflineChange = useCallback((val: boolean) => setOffline(val), []);
  const location = useLocation();

  if (location.pathname === "/login") {
    return <LoginPage />;
  }
  if (location.pathname === "/") {
    return <LandingPage />;
  }

  return (
    <ErrorBoundary>
      <Layout offline={offline}>
        <Routes>
        <Route
          path="/ledger"
          element={
            <RoleGuard allowedRoles={["auditor", "admin"]}>
              <RiskLedgerPage onOfflineChange={handleOfflineChange} />
            </RoleGuard>
          }
        />
        <Route
          path="/contracts/:contractId"
          element={
            <RoleGuard allowedRoles={["auditor", "admin"]}>
              <ContractDetailPage onOfflineChange={handleOfflineChange} />
            </RoleGuard>
          }
        />
        <Route
          path="/map"
          element={
            <RoleGuard allowedRoles={["dept_officer", "auditor", "site_engineer"]}>
              <CorridorMapPage />
            </RoleGuard>
          }
        />
        <Route
          path="/network"
          element={
            <RoleGuard allowedRoles={["auditor"]}>
              <BidderNetworkPage />
            </RoleGuard>
          }
        />
        <Route
          path="/field"
          element={
            <RoleGuard allowedRoles={["site_engineer"]}>
              <FieldCapturePage />
            </RoleGuard>
          }
        />
        <Route
          path="/settings"
          element={
            <RoleGuard allowedRoles={["admin"]}>
              <SettingsAuditPage />
            </RoleGuard>
          }
        />
        <Route
          path="/methodology"
          element={
            <RoleGuard allowedRoles={["auditor", "admin"]}>
              <MethodologyPage />
            </RoleGuard>
          }
        />
        <Route path="/public" element={<PublicPortalPage />} />
        <Route
          path="/contractor"
          element={
            <RoleGuard allowedRoles={["contractor"]}>
              <ContractorDashboardPage />
            </RoleGuard>
          }
        />
        <Route
          path="/tenders"
          element={
            <RoleGuard allowedRoles={["dept_officer"]}>
              <TenderManagementPage />
            </RoleGuard>
          }
        />
        <Route
          path="/audit-intelligence"
          element={
            <RoleGuard allowedRoles={["auditor"]}>
              <AuditIntelligencePage />
            </RoleGuard>
          }
        />
        <Route
          path="/satellite"
          element={
            <RoleGuard allowedRoles={["dept_officer", "auditor", "site_engineer"]}>
              <SatelliteVerificationPage />
            </RoleGuard>
          }
        />
        <Route path="/login" element={<LoginPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </ErrorBoundary>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
