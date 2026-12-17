import React, { useState, useEffect } from 'react';
import api from '../../services/api';
import { Button } from '../ui/Button';
import {
  Users,
  PlusCircle,
  RefreshCw,
  UserX,
  UserCheck,
  Trash2,
  AlertTriangle,
  CheckCircle2,
  AlertCircle,
  X,
} from 'lucide-react';

const getOfficerStatus = (o) => {
  const raw = String(o?.account_status || '').trim().toUpperCase();
  if (raw === 'ACTIVE' || raw === 'INACTIVE' || raw === 'DELETED') return raw;
  return o?.active === false ? 'INACTIVE' : 'ACTIVE';
};

export const DepartmentOfficersSection = ({ departments = [], isSuperAdmin = false }) => {
  const [officers, setOfficers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [successMsg, setSuccessMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  // Create officer modal
  const [createOpen, setCreateOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({
    officer_name: '',
    employee_id: '',
    email: '',
    username: '',
    phone: '',
    department_id: '',
    officer_role: 'Department Officer',
    password: '',
  });

  // Action modal: { type: 'DEACTIVATE' | 'ACTIVATE' | 'DELETE', officer }
  const [actionModal, setActionModal] = useState(null);
  const [reason, setReason] = useState('');
  const [deleteConfirmed, setDeleteConfirmed] = useState(false);
  const [activeTasks, setActiveTasks] = useState([]);
  const [availablePeers, setAvailablePeers] = useState([]);
  const [reassignOfficerId, setReassignOfficerId] = useState('');
  const [moveToQueue, setMoveToQueue] = useState(true);
  const [loadingAssignments, setLoadingAssignments] = useState(false);
  const [actionLoading, setActionLoading] = useState(false);
  const [modalError, setModalError] = useState('');

  const fetchOfficers = async () => {
    setLoading(true);
    try {
      const res = await api.get('/admin/department-officers');
      setOfficers(res.data || []);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchOfficers();
  }, []);

  const handleCreateOfficer = async (e) => {
    e.preventDefault();
    setCreating(true);
    setErrorMsg('');
    setSuccessMsg('');
    try {
      const res = await api.post('/admin/department-officers', form);
      setSuccessMsg(`Created department officer ${res.data?.officer_name} (${res.data?.employee_id}).`);
      setCreateOpen(false);
      setForm({
        officer_name: '',
        employee_id: '',
        email: '',
        username: '',
        phone: '',
        department_id: '',
        officer_role: 'Department Officer',
        password: '',
      });
      await fetchOfficers();
    } catch (err) {
      setErrorMsg(err.response?.data?.error || 'Failed to create department officer.');
    } finally {
      setCreating(false);
    }
  };

  const openActionModal = async (type, officer) => {
    setActionModal({ type, officer });
    setReason('');
    setDeleteConfirmed(false);
    setModalError('');
    setReassignOfficerId('');
    setMoveToQueue(true);
    setActiveTasks([]);
    setAvailablePeers([]);

    if ((type === 'DEACTIVATE' || type === 'DELETE') && isSuperAdmin) {
      setLoadingAssignments(true);
      try {
        const res = await api.get(`/admin/department-officers/${officer.id || officer._id}/active-assignments`);
        setActiveTasks(res.data?.active_tasks || []);
        setAvailablePeers(res.data?.available_officers || []);
      } catch (e) {
        console.error(e);
      } finally {
        setLoadingAssignments(false);
      }
    }
  };

  const closeActionModal = () => {
    if (actionLoading) return;
    setActionModal(null);
    setModalError('');
  };

  const handleActionSubmit = async (e) => {
    e.preventDefault();
    if (!actionModal || !isSuperAdmin) return;
    const { type, officer } = actionModal;
    const oid = officer.id || officer._id;

    if (type === 'DELETE') {
      if (!reason.trim()) {
        setModalError('A deletion reason is required.');
        return;
      }
      if (!deleteConfirmed) {
        setModalError('Please confirm soft deletion of this department officer.');
        return;
      }
    }

    setActionLoading(true);
    setModalError('');
    setSuccessMsg('');
    setErrorMsg('');

    try {
      let res;
      if (type === 'DEACTIVATE') {
        res = await api.put(`/admin/department-officers/${oid}/deactivate`, {
          confirm: true,
          reason: reason.trim(),
          reassign_to_officer_id: reassignOfficerId || null,
        });
      } else if (type === 'ACTIVATE') {
        res = await api.put(`/admin/department-officers/${oid}/activate`, {
          confirm: true,
          reason: reason.trim(),
        });
      } else if (type === 'DELETE') {
        res = await api.delete(`/admin/department-officers/${oid}`, {
          data: {
            confirm: true,
            reason: reason.trim(),
            reassign_to_officer_id: reassignOfficerId || null,
            move_to_unassigned_queue: !reassignOfficerId && moveToQueue,
          },
        });
      }

      if (res?.data?.officer) {
        const updated = res.data.officer;
        setOfficers((prev) =>
          prev.map((item) => ((item.id || item._id) === (updated.id || updated._id) ? { ...item, ...updated } : item))
        );
      } else {
        await fetchOfficers();
      }
      setSuccessMsg(res?.data?.message || 'Officer account status updated.');
      setActionModal(null);
    } catch (err) {
      const msg = err.response?.data?.error || err.response?.data?.message || 'Action failed.';
      setModalError(msg);
      setErrorMsg(msg);
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <div className="space-y-4 pt-4">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h3 className="text-xl font-extrabold text-white flex items-center gap-2">
            <Users className="w-5 h-5 text-civic-400" />
            <span>Department User Management (Officers)</span>
          </h3>
          <p className="text-xs text-slate-400 mt-1">
            Manage municipal department officer accounts, active task handovers, reactivation, and soft deletion
          </p>
        </div>

        <div className="flex items-center space-x-2">
          {isSuperAdmin && (
            <Button variant="primary" size="sm" onClick={() => setCreateOpen(true)}>
              <PlusCircle className="w-3.5 h-3.5 mr-1.5" />
              <span>Add Department Officer</span>
            </Button>
          )}
          <Button variant="secondary" size="sm" onClick={fetchOfficers} title="Refresh officers">
            <RefreshCw className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {successMsg && (
        <div className="p-3 rounded-xl bg-emerald-950/40 border border-emerald-800/60 text-emerald-300 text-xs flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
            <span>{successMsg}</span>
          </div>
          <button type="button" onClick={() => setSuccessMsg('')} className="text-emerald-400 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {errorMsg && (
        <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 text-xs flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{errorMsg}</span>
          </div>
          <button type="button" onClick={() => setErrorMsg('')} className="text-rose-400 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      <div className="glass-panel rounded-2xl border border-slate-800 overflow-hidden">
        {loading ? (
          <div className="text-center py-14 text-slate-400 text-xs">Loading department officers...</div>
        ) : officers.length === 0 ? (
          <div className="text-center py-14 text-slate-500 text-xs">
            No individual department officers registered yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/80 text-slate-400 border-b border-slate-800 font-semibold">
                <tr>
                  <th className="p-3.5">Officer Name</th>
                  <th className="p-3.5">Officer ID</th>
                  <th className="p-3.5">Registered Email</th>
                  <th className="p-3.5">Mobile Number</th>
                  <th className="p-3.5">Assigned Department</th>
                  <th className="p-3.5">Officer Role</th>
                  <th className="p-3.5">Registration Date</th>
                  <th className="p-3.5">Last Login</th>
                  <th className="p-3.5">Account Status</th>
                  <th className="p-3.5">Deactivate</th>
                  <th className="p-3.5">Delete</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {officers.map((o) => {
                  const status = getOfficerStatus(o);
                  const isActive = status === 'ACTIVE';
                  const isInactive = status === 'INACTIVE';
                  const isDeleted = status === 'DELETED';
                  return (
                    <tr key={o.id || o._id} className="hover:bg-slate-900/40 transition">
                      <td className="p-3.5 font-semibold text-white">
                        <div>{o.officer_name}</div>
                        <div className="text-[10px] font-mono text-slate-500">@{o.username}</div>
                      </td>
                      <td className="p-3.5 font-mono text-slate-300">{o.employee_id || o.officer_id}</td>
                      <td className="p-3.5 font-mono text-slate-300">{o.email}</td>
                      <td className="p-3.5 text-slate-400">{o.phone || 'N/A'}</td>
                      <td className="p-3.5 text-slate-200">{o.department_name || 'N/A'}</td>
                      <td className="p-3.5 text-slate-300">{o.officer_role || 'Department Officer'}</td>
                      <td className="p-3.5 text-slate-500">
                        {o.created_at ? new Date(o.created_at).toLocaleDateString() : 'N/A'}
                      </td>
                      <td className="p-3.5 text-slate-500">
                        {o.last_login ? new Date(o.last_login).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }) : 'Never'}
                      </td>
                      <td className="p-3.5">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                            isActive
                              ? 'bg-emerald-950 text-emerald-300 border border-emerald-800'
                              : isInactive
                              ? 'bg-amber-950 text-amber-300 border border-amber-800'
                              : 'bg-rose-950 text-rose-300 border border-rose-800'
                          }`}
                        >
                          {status}
                        </span>
                      </td>
                      <td className="p-3.5">
                        {isActive && (
                          <button
                            type="button"
                            disabled={!isSuperAdmin}
                            onClick={() => openActionModal('DEACTIVATE', o)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-amber-950/50 text-amber-300 border border-amber-800/70 hover:bg-amber-950 disabled:opacity-40 disabled:cursor-not-allowed transition"
                          >
                            <UserX className="w-3.5 h-3.5" />
                            <span>Deactivate</span>
                          </button>
                        )}
                        {isInactive && (
                          <button
                            type="button"
                            disabled={!isSuperAdmin}
                            onClick={() => openActionModal('ACTIVATE', o)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-emerald-950/50 text-emerald-300 border border-emerald-800/70 hover:bg-emerald-950 disabled:opacity-40 disabled:cursor-not-allowed transition"
                          >
                            <UserCheck className="w-3.5 h-3.5" />
                            <span>Activate</span>
                          </button>
                        )}
                        {isDeleted && <span className="text-[11px] text-slate-500 italic">Deleted</span>}
                      </td>
                      <td className="p-3.5">
                        <button
                          type="button"
                          disabled={!isSuperAdmin || isDeleted}
                          onClick={() => openActionModal('DELETE', o)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-rose-950/50 text-rose-300 border border-rose-800/70 hover:bg-rose-950 disabled:opacity-40 disabled:cursor-not-allowed transition"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          <span>{isDeleted ? 'Deleted' : 'Delete'}</span>
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Create Officer Modal */}
      {createOpen && (
        <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="max-w-md w-full glass-panel p-6 rounded-3xl border border-slate-800 space-y-4 text-xs">
            <h3 className="text-base font-bold text-white">Create Department Officer Account</h3>
            <form onSubmit={handleCreateOfficer} className="space-y-3">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-300 mb-1">Officer Name</label>
                  <input
                    type="text"
                    required
                    value={form.officer_name}
                    onChange={(e) => setForm({ ...form, officer_name: e.target.value })}
                    placeholder="Jane Officer"
                    className="w-full bg-slate-950 text-slate-100 p-2 rounded-xl border border-slate-800 outline-none"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 mb-1">Officer / Employee ID</label>
                  <input
                    type="text"
                    value={form.employee_id}
                    onChange={(e) => setForm({ ...form, employee_id: e.target.value })}
                    placeholder="OFF-101 (auto if blank)"
                    className="w-full bg-slate-950 text-slate-100 p-2 rounded-xl border border-slate-800 outline-none"
                  />
                </div>
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Assigned Department</label>
                <select
                  required
                  value={form.department_id}
                  onChange={(e) => setForm({ ...form, department_id: e.target.value })}
                  className="w-full bg-slate-950 text-slate-100 p-2 rounded-xl border border-slate-800 outline-none"
                >
                  <option value="">Select department...</option>
                  {departments.map((d) => (
                    <option key={d.id || d._id} value={d.id || d._id}>
                      {d.department_name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-300 mb-1">Registered Email</label>
                  <input
                    type="email"
                    required
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                    placeholder="officer@civicai.gov"
                    className="w-full bg-slate-950 text-slate-100 p-2 rounded-xl border border-slate-800 outline-none"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 mb-1">Mobile Number</label>
                  <input
                    type="text"
                    value={form.phone}
                    onChange={(e) => setForm({ ...form, phone: e.target.value })}
                    placeholder="+91..."
                    className="w-full bg-slate-950 text-slate-100 p-2 rounded-xl border border-slate-800 outline-none"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-slate-300 mb-1">Username</label>
                  <input
                    type="text"
                    required
                    value={form.username}
                    onChange={(e) => setForm({ ...form, username: e.target.value })}
                    placeholder="officer_1"
                    className="w-full bg-slate-950 text-slate-100 p-2 rounded-xl border border-slate-800 outline-none"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 mb-1">Officer Role</label>
                  <input
                    type="text"
                    value={form.officer_role}
                    onChange={(e) => setForm({ ...form, officer_role: e.target.value })}
                    placeholder="Field Supervisor"
                    className="w-full bg-slate-950 text-slate-100 p-2 rounded-xl border border-slate-800 outline-none"
                  />
                </div>
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Initial Password (min 6 chars)</label>
                <input
                  type="password"
                  required
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  placeholder="••••••••"
                  className="w-full bg-slate-950 text-slate-100 p-2 rounded-xl border border-slate-800 outline-none"
                />
              </div>
              <div className="flex justify-end space-x-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setCreateOpen(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" size="sm" loading={creating}>
                  Create Officer
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Deactivate / Activate / Delete Confirmation Dialog */}
      {actionModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4" role="dialog" aria-modal="true">
          <div className="max-w-lg w-full glass-panel p-6 rounded-2xl border border-slate-800 shadow-2xl relative space-y-4 text-xs">
            <button
              type="button"
              onClick={closeActionModal}
              disabled={actionLoading}
              className="absolute top-4 right-4 p-1.5 rounded-lg text-slate-400 hover:text-white"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="flex items-start gap-3">
              <div
                className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 border ${
                  actionModal.type === 'ACTIVATE'
                    ? 'bg-emerald-950/50 border-emerald-800 text-emerald-400'
                    : actionModal.type === 'DEACTIVATE'
                    ? 'bg-amber-950/50 border-amber-800 text-amber-400'
                    : 'bg-rose-950/50 border-rose-800 text-rose-400'
                }`}
              >
                {actionModal.type === 'ACTIVATE' ? <UserCheck className="w-5 h-5" /> : <AlertTriangle className="w-5 h-5" />}
              </div>
              <div>
                <h3 className="text-base font-bold text-white">
                  {actionModal.type === 'DEACTIVATE'
                    ? 'Confirm Department Officer Deactivation'
                    : actionModal.type === 'ACTIVATE'
                    ? 'Confirm Officer Account Reactivation'
                    : 'Confirm Officer Soft Deletion'}
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  {actionModal.officer.officer_name} &bull; ID: {actionModal.officer.employee_id || actionModal.officer.officer_id} &bull;{' '}
                  {actionModal.officer.department_name}
                </p>
              </div>
            </div>

            {(actionModal.type === 'DEACTIVATE' || actionModal.type === 'DELETE') && (
              <div className="p-3 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2">
                <div className="font-semibold text-slate-200">Active Assignments Check</div>
                {loadingAssignments ? (
                  <div className="text-slate-400">Checking active complaint tasks...</div>
                ) : activeTasks.length === 0 ? (
                  <div className="text-emerald-400">No active complaint tasks assigned to this officer.</div>
                ) : (
                  <div className="space-y-2">
                    <div className="text-amber-300">
                      {activeTasks.length} active task(s) found: {activeTasks.map((t) => t.complaint_id).join(', ')}. Complaint records and departmental responsibility remain preserved.
                    </div>
                    {availablePeers.length > 0 ? (
                      <div>
                        <label className="block text-slate-300 mb-1">Reassign Active Tasks To Peer Officer (Optional)</label>
                        <select
                          value={reassignOfficerId}
                          onChange={(e) => setReassignOfficerId(e.target.value)}
                          className="w-full bg-slate-950 text-slate-100 p-2 rounded-lg border border-slate-800 outline-none"
                        >
                          <option value="">Move to Departmental Unassigned Queue</option>
                          {availablePeers.map((p) => (
                            <option key={p.id || p._id} value={p.id || p._id}>
                              {p.officer_name} ({p.employee_id})
                            </option>
                          ))}
                        </select>
                      </div>
                    ) : (
                      <div className="text-slate-400">
                        No other active officers in this department; active tasks will be placed safely in the authorized departmental unassigned queue.
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {modalError && (
              <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-800 text-rose-300 flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                <span>{modalError}</span>
              </div>
            )}

            <form onSubmit={handleActionSubmit} className="space-y-3">
              <div>
                <label className="block font-semibold text-slate-300 mb-1">
                  {actionModal.type === 'DELETE' ? 'Deletion Reason (required)' : 'Reason / Audit Note (optional)'}
                </label>
                <textarea
                  rows={2}
                  required={actionModal.type === 'DELETE'}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Enter administrative reason..."
                  className="w-full bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 outline-none resize-none"
                />
              </div>

              {actionModal.type === 'DELETE' && (
                <label className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-900/70 border border-slate-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={deleteConfirmed}
                    onChange={(e) => setDeleteConfirmed(e.target.checked)}
                    className="mt-0.5 rounded border-slate-700 bg-slate-950 text-rose-600"
                  />
                  <span className="text-slate-300 leading-snug">
                    I confirm soft deletion of {actionModal.officer.officer_name} ({actionModal.officer.employee_id}) in {actionModal.officer.department_name}. Historical activities, complaint assignments, and department records will remain preserved.
                  </span>
                </label>
              )}

              <div className="flex justify-end gap-2 pt-1">
                <Button type="button" variant="secondary" size="sm" onClick={closeActionModal} disabled={actionLoading}>
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant={actionModal.type === 'ACTIVATE' ? 'success' : 'danger'}
                  size="sm"
                  loading={actionLoading}
                  disabled={actionModal.type === 'DELETE' && (!deleteConfirmed || !reason.trim())}
                >
                  {actionModal.type === 'DEACTIVATE'
                    ? 'Confirm Deactivate'
                    : actionModal.type === 'ACTIVATE'
                    ? 'Confirm Activate'
                    : 'Confirm Soft Delete'}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
