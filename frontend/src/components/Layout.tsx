import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  BookOpen,
  Briefcase,
  Building2,
  Camera,
  ChevronLeft,
  ChevronRight,
  FileSpreadsheet,
  Globe,
  Lock,
  LogOut,
  Map as MapIcon,
  Menu,
  Network,
  Radar,
  Satellite,
  Search,
  Settings,
  ShieldCheck,
  X,
} from "lucide-react";
import { LEAD_DISCLAIMER } from "../api/client";

interface LayoutProps {
  children: ReactNode;
  offline?: boolean;
}

interface NavItem {
  to: string;
  label: string;
  icon: typeof Globe;
  end: boolean;
  roles?: string[];
}

interface NavGroup {
  group: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    group: "Overview",
    items: [
      { to: "/", label: "Overview", icon: Globe, end: true },
      { to: "/public", label: "Public Portal", icon: Globe, end: false },
      {
        to: "/ledger",
        label: "Risk Ledger",
        icon: FileSpreadsheet,
        end: false,
        roles: ["auditor", "admin"],
      },
    ],
  },
  {
    group: "Procurement",
    items: [
      {
        to: "/tenders",
        label: "Tender Management",
        icon: Building2,
        end: false,
        roles: ["dept_officer"],
      },
      {
        to: "/contractor",
        label: "Contractor Portal",
        icon: Briefcase,
        end: false,
        roles: ["contractor"],
      },
      {
        to: "/network",
        label: "Bidder Network",
        icon: Network,
        end: false,
        roles: ["auditor"],
      },
    ],
  },
  {
    group: "Intelligence",
    items: [
      {
        to: "/audit-intelligence",
        label: "Audit Intelligence",
        icon: ShieldCheck,
        end: false,
        roles: ["auditor"],
      },
      {
        to: "/map",
        label: "Corridor Map",
        icon: MapIcon,
        end: false,
        roles: ["dept_officer", "auditor", "site_engineer"],
      },
      {
        to: "/methodology",
        label: "Methodology",
        icon: BookOpen,
        end: false,
        roles: ["auditor", "admin"],
      },
    ],
  },
  {
    group: "Evidence",
    items: [
      {
        to: "/satellite",
        label: "Satellite Monitoring",
        icon: Satellite,
        end: false,
        roles: ["dept_officer", "auditor", "site_engineer"],
      },
      {
        to: "/field",
        label: "Field Photos",
        icon: Camera,
        end: false,
        roles: ["site_engineer"],
      },
    ],
  },
  {
    group: "Administration",
    items: [
      {
        to: "/settings",
        label: "Rules & Audit",
        icon: Settings,
        end: false,
        roles: ["admin"],
      },
      { to: "/login", label: "Role Login", icon: Lock, end: false },
    ],
  },
];

export function Layout({ children, offline = false }: LayoutProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [jumpId, setJumpId] = useState("");
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const activeRole =
    typeof window !== "undefined" ? localStorage.getItem("pw_role") : null;

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      } else if (e.key === "Escape") {
        setPaletteOpen(false);
        setMobileOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const contractMatch = location.pathname.match(/^\/contracts\/(.+)$/);
  const activeContractId = contractMatch
    ? decodeURIComponent(contractMatch[1])
    : null;

  const handleJump = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = jumpId.trim();
    if (!trimmed) return;
    setPaletteOpen(false);
    setJumpId("");
    navigate(`/contracts/${encodeURIComponent(trimmed)}`);
  };

  const handleSignOut = () => {
    localStorage.removeItem("pw_token");
    localStorage.removeItem("pw_role");
    localStorage.removeItem("pw_org_id");
    localStorage.removeItem("pw_demo_preview");
    navigate("/login");
  };

  const visibleGroups = NAV_GROUPS.map((group) => ({
    ...group,
    items: group.items.filter((item) => {
      if (!activeRole) return true;
      if (!item.roles) return true;
      return item.roles.includes(activeRole);
    }),
  })).filter((g) => g.items.length > 0);

  const sidebarContent = (isMobile: boolean) => (
    <div className="flex h-full flex-col justify-between bg-[#101827] text-[#F7F7F2] px-3 py-5">
      <div>
        <div className="flex items-center justify-between gap-2 px-2 pb-4 border-b border-white/10">
          <Link
            to="/"
            onClick={() => setMobileOpen(false)}
            className="flex items-center gap-2.5 min-w-0"
          >
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#172235] border border-white/10">
              <Radar className="h-4 w-4 text-[#40A982]" aria-hidden="true" />
            </span>
            {(!collapsed || isMobile) && (
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold tracking-tight text-white">
                  Project Watch
                </p>
                <p className="truncate text-[10px] uppercase tracking-[0.12em] text-[#929CAB]">
                  Audit Intelligence
                </p>
              </div>
            )}
          </Link>

          {isMobile ? (
            <button
              type="button"
              aria-label="Close navigation menu"
              onClick={() => setMobileOpen(false)}
              className="rounded-lg p-1.5 text-[#929CAB] hover:bg-white/10 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          ) : (
            <button
              type="button"
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              onClick={() => setCollapsed((c) => !c)}
              className="hidden md:inline-flex rounded-lg p-1.5 text-[#929CAB] hover:bg-white/10 hover:text-white cursor-pointer"
            >
              {collapsed ? (
                <ChevronRight className="h-4 w-4" />
              ) : (
                <ChevronLeft className="h-4 w-4" />
              )}
            </button>
          )}
        </div>

        <button
          type="button"
          onClick={() => {
            setMobileOpen(false);
            setPaletteOpen(true);
          }}
          className="mt-4 w-full flex items-center justify-between rounded-lg border border-white/10 bg-[#172235] px-3 py-2 text-xs text-[#929CAB] hover:border-[#40A982]/60 hover:text-white transition-colors cursor-pointer"
        >
          <span className="flex items-center gap-2 truncate">
            <Search className="h-3.5 w-3.5 shrink-0 text-[#40A982]" aria-hidden="true" />
            {(!collapsed || isMobile) && <span>Jump to contract...</span>}
          </span>
          {(!collapsed || isMobile) && (
            <kbd className="font-mono-tabular text-[10px] rounded bg-[#101827] px-1.5 py-0.5 border border-white/10 text-[#929CAB]">
              ⌘K
            </kbd>
          )}
        </button>

        <nav className="mt-5 space-y-5" aria-label="Audit sections">
          {visibleGroups.map((group) => (
            <div key={group.group}>
              {(!collapsed || isMobile) && (
                <p className="px-3 mb-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#929CAB]">
                  {group.group}
                </p>
              )}
              <div className="space-y-1">
                {group.items.map(({ to, label, icon: Icon, end }) => (
                  <NavLink
                    key={to}
                    to={to}
                    end={end}
                    onClick={() => setMobileOpen(false)}
                    title={collapsed && !isMobile ? label : undefined}
                    className={({ isActive }) =>
                      `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                        isActive
                          ? "bg-[#40A982] text-[#101827] font-semibold"
                          : "text-[#cbd5e1] hover:bg-[#172235] hover:text-white"
                      }`
                    }
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    {(!collapsed || isMobile) && (
                      <span className="truncate">{label}</span>
                    )}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
      </div>

      <div className="mt-6 pt-4 border-t border-white/10 space-y-2.5 text-[11px] text-[#929CAB]">
        {activeRole && (!collapsed || isMobile) && (
          <div className="flex items-center justify-between rounded-lg border border-white/10 bg-[#172235] px-2.5 py-2">
            <div>
              <p className="text-[10px] uppercase tracking-wider text-[#929CAB]">
                Active Role
              </p>
              <p className="font-mono-tabular text-xs font-semibold text-[#40A982]">
                {activeRole}
              </p>
            </div>
            <button
              type="button"
              onClick={handleSignOut}
              title="Sign out"
              className="rounded-md p-1.5 text-[#929CAB] hover:bg-white/10 hover:text-white cursor-pointer"
            >
              <LogOut className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
        {offline && (!collapsed || isMobile) && (
          <p className="rounded-lg bg-[#E6A84A]/15 border border-[#E6A84A]/35 px-2.5 py-1.5 text-[#f5cb86]">
            API offline — showing synthetic preview data.
          </p>
        )}
        {(!collapsed || isMobile) && (
          <p className="leading-relaxed opacity-80">{LEAD_DISCLAIMER}</p>
        )}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-[#F7F7F2] text-[#101827]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-[#101827] focus:px-3 focus:py-2 focus:text-sm focus:text-white"
      >
        Skip to main content
      </a>

      {/* Desktop Sidebar */}
      <aside
        aria-label="Primary navigation"
        className={`hidden md:block shrink-0 border-r border-[#1e293b] transition-all duration-150 ${
          collapsed ? "w-[72px]" : "w-64"
        }`}
      >
        <div className="sticky top-0 h-screen overflow-y-auto">
          {sidebarContent(false)}
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex md:hidden bg-black/50"
          onClick={() => setMobileOpen(false)}
        >
          <aside
            aria-label="Mobile navigation"
            className="w-72 max-w-[85vw] h-full overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            {sidebarContent(true)}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 border-b border-[#e4e2da] bg-[#F7F7F2]/90 backdrop-blur-md px-4 sm:px-6 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setMobileOpen(true)}
              className="inline-flex md:hidden items-center justify-center rounded-lg border border-[#cfc9be] bg-white p-1.5 text-[#101827]"
            >
              <Menu className="h-4 w-4" />
            </button>
            <nav
              aria-label="Breadcrumb"
              className="flex items-center gap-1.5 text-xs text-[#64748b] truncate"
            >
              <Link to="/" className="hover:text-[#101827] font-medium">
                Project Watch
              </Link>
              {activeContractId && (
                <>
                  <ChevronRight className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="font-mono-tabular font-semibold text-[#101827] truncate">
                    {activeContractId}
                  </span>
                </>
              )}
              {!activeContractId && location.pathname !== "/" && (
                <>
                  <ChevronRight className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="font-semibold text-[#101827] capitalize truncate">
                    {location.pathname.replace("/", "").replace("-", " ")}
                  </span>
                </>
              )}
            </nav>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-[#e4e2da] bg-white px-2.5 py-0.5 text-[11px] font-mono-tabular text-[#475569]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#40A982]" />
              Rules v1 · 5 Modules
            </span>
          </div>
        </header>

        <main
          id="main-content"
          className="flex-1 px-4 sm:px-6 py-6 max-w-7xl w-full mx-auto"
        >
          {typeof window !== "undefined" &&
            localStorage.getItem("pw_demo_preview") === "true" && (
              <div className="mb-5 rounded-xl border border-[#E6A84A]/50 bg-[#E6A84A]/12 px-4 py-2.5 text-xs text-[#78350f] flex flex-wrap items-center justify-between gap-2">
                <span>
                  <strong>Synthetic Demo Preview Mode:</strong> Backend API is unreachable from this static host; displaying clearly labelled synthetic sample records.
                </span>
                <button
                  type="button"
                  onClick={handleSignOut}
                  className="font-semibold underline underline-offset-2 cursor-pointer"
                >
                  Exit preview
                </button>
              </div>
            )}
          {children}
        </main>
      </div>

      {/* Quick-Jump Command Palette Modal */}
      {paletteOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Jump to contract"
          className="fixed inset-0 z-50 bg-[#101827]/50 backdrop-blur-xs flex items-start justify-center pt-24 px-4"
          onClick={() => setPaletteOpen(false)}
        >
          <form
            onSubmit={handleJump}
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-2xl border border-[#cfc9be] bg-white p-5 shadow-2xl"
          >
            <label
              htmlFor="quick-jump-input"
              className="block text-xs font-semibold uppercase tracking-wider text-[#64748b] mb-2"
            >
              Open Contract Dossier by ID
            </label>
            <div className="flex gap-2">
              <input
                id="quick-jump-input"
                type="text"
                autoFocus
                placeholder="e.g. PMGSY-UP-031"
                value={jumpId}
                onChange={(e) => setJumpId(e.target.value)}
                className="flex-1 rounded-full border border-[#cfc9be] px-4 py-2 text-sm font-mono-tabular focus:outline-2 focus:outline-[#101827]"
              />
              <button type="submit" className="btn-primary">
                Open
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
