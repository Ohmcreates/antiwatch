import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import {
  getAuditTrail,
  getCsvExportUrl,
  listRules,
  updateRule,
  type AuditTrailOut,
  type RuleConfigOut,
} from "../api/client";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

interface AdminUserRow {
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  org_id?: string | null;
  is_active: boolean;
}

interface AdminOrgRow {
  org_id: string;
  name: string;
  org_type: string;
  registration_no?: string | null;
  approval_status: string;
}

export function SettingsAuditPage() {
  const [rules, setRules] = useState<RuleConfigOut[]>([]);
  const [audit, setAudit] = useState<AuditTrailOut>({ data_access_logs: [], reviews: [] });
  const [users, setUsers] = useState<AdminUserRow[]>([]);
  const [orgs, setOrgs] = useState<AdminOrgRow[]>([]);
  const [sysLogs, setSysLogs] = useState<Array<Record<string, unknown>>>([]);
  const [userQuery, setUserQuery] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  const token = localStorage.getItem("pw_token") ?? "";
  const role = localStorage.getItem("pw_role") ?? "";

  const loadAdminData = async () => {
    if (!token || role !== "admin") return;
    const headers = { Authorization: `Bearer ${token}` };
    const [uRes, oRes, lRes] = await Promise.all([
      fetch(`${API_BASE}/admin/users`, { headers }),
      fetch(`${API_BASE}/admin/orgs`, { headers }),
      fetch(`${API_BASE}/admin/audit-logs`, { headers }),
    ]);
    if (uRes.ok) setUsers(await uRes.json());
    if (oRes.ok) setOrgs(await oRes.json());
    if (lRes.ok) setSysLogs(await lRes.json());
  };

  useEffect(() => {
    listRules().then(setRules);
    getAuditTrail().then(setAudit);
    void loadAdminData();
  }, []);

  const handleUserAction = async (userId: string, action: "suspend" | "reactivate" | "revoke-sessions") => {
    const res = await fetch(`${API_BASE}/admin/users/${encodeURIComponent(userId)}/${action}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    const body = await res.json().catch(() => ({}));
    setStatusMsg(res.ok ? `User ${userId}: ${action} complete` : body.detail ?? "Action failed");
    await loadAdminData();
  };

  const handleRoleAssign = async (userId: string, newRole: string) => {
    const res = await fetch(`${API_BASE}/admin/users/${encodeURIComponent(userId)}/role`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ role: newRole }),
    });
    setStatusMsg(res.ok ? `Updated ${userId} role -> ${newRole}` : "Role update failed");
    await loadAdminData();
  };

  const handleOrgApprove = async (orgId: string, status: "approved" | "rejected") => {
    const res = await fetch(`${API_BASE}/admin/orgs/${encodeURIComponent(orgId)}/approve?status=${status}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    setStatusMsg(res.ok ? `Organization ${orgId} -> ${status}` : "Org update failed");
    await loadAdminData();
  };

  const handleActionChange = async (ruleKey: string, action: string) => {
    try {
      const updated = await updateRule(ruleKey, { action });
      setRules((prev) => prev.map((r) => (r.rule_key === ruleKey ? updated : r)));
      setStatusMsg(`Updated ${ruleKey} -> ${action}`);
    } catch {
      setStatusMsg("API offline — preview only.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-[#e4e2da] pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#40A982]">
            System Governance
          </p>
          <h1 className="mt-1 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
            Configurable Rules &amp; Audit Trail
          </h1>
          <p className="text-sm text-[#475569] mt-1.5">
            Configure automated review actions per rule and inspect privacy-governed access logs.
          </p>
        </div>
        <a
          href={getCsvExportUrl()}
          className="btn-primary shrink-0"
        >
          <Download className="h-3.5 w-3.5" aria-hidden="true" />
          Export Contracts CSV
        </a>
      </div>

      {statusMsg && <p className="text-xs text-[#15803d]">{statusMsg}</p>}

      <section className="dossier-card overflow-hidden">
        <div className="px-5 py-3 border-b border-[#e5e2dc] bg-[#f7f6f2]">
          <h2 className="text-sm font-semibold">Rule Action Policy</h2>
        </div>
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-[#e5e2dc] text-xs text-[#57534e]">
              <th className="py-2.5 px-4">Rule Key</th>
              <th className="py-2.5 px-4">Severity</th>
              <th className="py-2.5 px-4">Weight</th>
              <th className="py-2.5 px-4">Auto-Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#e5e2dc]">
            {rules.map((r) => (
              <tr key={r.rule_key}>
                <td className="py-2.5 px-4 font-mono-tabular text-xs font-semibold">{r.rule_key}</td>
                <td className="py-2.5 px-4 capitalize text-xs">{r.severity}</td>
                <td className="py-2.5 px-4 font-mono-tabular text-xs">{r.weight}</td>
                <td className="py-2.5 px-4">
                  <select
                    aria-label={`Action for ${r.rule_key}`}
                    value={r.action}
                    onChange={(e) => handleActionChange(r.rule_key, e.target.value)}
                    className="rounded border border-[#e5e2dc] bg-white px-2 py-1 text-xs"
                  >
                    <option value="no_action">no_action</option>
                    <option value="send_to_review">send_to_review</option>
                    <option value="request_clarification">request_clarification</option>
                    <option value="hold_award_review">hold_award_review</option>
                    <option value="escalate">escalate</option>
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <section className="dossier-card p-5 space-y-2">
          <h2 className="text-sm font-semibold">Personal Data Access Log ({audit.data_access_logs.length})</h2>
          {audit.data_access_logs.length === 0 ? (
            <p className="text-xs text-[#57534e]">No company/director views logged yet.</p>
          ) : (
            <ul className="space-y-1.5 text-xs font-mono-tabular">
              {audit.data_access_logs.slice(0, 15).map((l) => (
                <li key={l.id} className="border-b border-[#e5e2dc] pb-1">
                  {l.user} viewed {l.entity_type} {l.entity_id}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="dossier-card p-5 space-y-2">
          <h2 className="text-sm font-semibold">Recent Auditor Reviews ({audit.reviews.length})</h2>
          {audit.reviews.length === 0 ? (
            <p className="text-xs text-[#57534e]">No reviews submitted yet.</p>
          ) : (
            <ul className="space-y-1.5 text-xs">
              {audit.reviews.slice(0, 15).map((rv) => (
                <li key={rv.id} className="border-b border-[#e5e2dc] pb-1">
                  <strong className="font-mono-tabular">{rv.contract_id}</strong> · {rv.status} ({rv.reviewer})
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {role === "admin" && (
        <div className="space-y-6">
          <section className="dossier-card p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">Administrator User Management ({users.length})</h2>
              <input
                type="text"
                placeholder="Search users by email or name..."
                value={userQuery}
                onChange={(e) => setUserQuery(e.target.value)}
                className="rounded border border-[#e5e2dc] px-3 py-1 text-xs"
              />
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#e5e2dc] text-[#57534e]">
                  <tr>
                    <th className="py-2 px-2">User</th>
                    <th className="py-2 px-2">Role</th>
                    <th className="py-2 px-2">Status</th>
                    <th className="py-2 px-2">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#e5e2dc]">
                  {users
                    .filter((u) => !userQuery || u.email.toLowerCase().includes(userQuery.toLowerCase()) || u.full_name.toLowerCase().includes(userQuery.toLowerCase()))
                    .map((u) => (
                      <tr key={u.user_id}>
                        <td className="py-2 px-2">{u.full_name} ({u.email})</td>
                        <td className="py-2 px-2">
                          <select
                            aria-label={`Role for ${u.email}`}
                            value={u.role}
                            onChange={(e) => handleRoleAssign(u.user_id, e.target.value)}
                            className="rounded border border-[#e5e2dc] bg-white px-2 py-1"
                          >
                            <option value="contractor">contractor</option>
                            <option value="dept_officer">dept_officer</option>
                            <option value="auditor">auditor</option>
                            <option value="site_engineer">site_engineer</option>
                            <option value="admin">admin</option>
                          </select>
                        </td>
                        <td className="py-2 px-2 font-mono-tabular">{u.is_active ? "active" : "suspended"}</td>
                        <td className="py-2 px-2 flex gap-2">
                          <button type="button" onClick={() => handleUserAction(u.user_id, u.is_active ? "suspend" : "reactivate")} className="underline">
                            {u.is_active ? "Suspend" : "Reactivate"}
                          </button>
                          <button type="button" onClick={() => handleUserAction(u.user_id, "revoke-sessions")} className="underline">
                            Revoke Sessions
                          </button>
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="dossier-card p-5 space-y-2">
            <h2 className="text-sm font-semibold">Organization Approvals ({orgs.length})</h2>
            <div className="space-y-2 text-xs">
              {orgs.map((o) => (
                <div key={o.org_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e5e2dc] pb-2">
                  <span><strong>{o.name}</strong> ({o.org_type}) · {o.approval_status}</span>
                  <div className="flex gap-2">
                    <button type="button" onClick={() => handleOrgApprove(o.org_id, "approved")} className="rounded bg-[#141413] px-2.5 py-1 text-white">Approve</button>
                    <button type="button" onClick={() => handleOrgApprove(o.org_id, "rejected")} className="rounded border border-[#e5e2dc] px-2.5 py-1">Reject</button>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="dossier-card p-5 space-y-2">
            <h2 className="text-sm font-semibold">Immutable System Audit Logs ({sysLogs.length})</h2>
            <ul className="space-y-1 text-xs font-mono-tabular max-h-48 overflow-y-auto">
              {sysLogs.slice(0, 25).map((l, i) => (
                <li key={i} className="border-b border-[#e5e2dc] pb-1">
                  {String(l.created_at ?? "")} · {String(l.actor_role ?? "")} · {String(l.action)} · {String(l.entity_type)}:{String(l.entity_id)}
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </div>
  );
}
