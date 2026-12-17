import React, { useState, useEffect } from 'react';
import api from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { Button } from '../../components/ui/Button';
import {
  RefreshCw,
  UserX,
  UserCheck,
  Trash2,
  AlertTriangle,
  CheckCircle2,
  AlertCircle,
  X,
} from 'lucide-react';

const getAccountStatus = (u) => {
  const raw = String(u?.account_status || '').trim().toUpperCase();
  if (raw === 'ACTIVE' || raw === 'INACTIVE' || raw === 'DELETED') return raw;
  return u?.active === false ? 'INACTIVE' : 'ACTIVE';
};

export const AdminUsers = () => {
  const { role } = useAuth();
  const isSuperAdmin = role === 'SUPER_ADMIN';

  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [successMsg, setSuccessMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  // Confirmation modal state: { type: 'DEACTIVATE' | 'ACTIVATE' | 'DELETE', user }
  const [confirmModal, setConfirmModal] = useState(null);
  const [reason, setReason] = useState('');
  const [deleteConfirmed, setDeleteConfirmed] = useState(false);
  const [modalError, setModalError] = useState('');

  const fetchUsers = async () => {
    setLoading(true);
    try {
      const res = await api.get('/admin/users');
      setUsers(res.data || []);
    } catch (e) {
      console.error(e);
      setErrorMsg(e.response?.data?.error || 'Failed to load registered citizens.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchUsers();
  }, []);

  const openModal = (type, targetUser) => {
    setModalError('');
    setReason('');
    setDeleteConfirmed(false);
    setConfirmModal({ type, user: targetUser });
  };

  const closeModal = () => {
    if (actionLoading) return;
    setConfirmModal(null);
    setModalError('');
    setReason('');
    setDeleteConfirmed(false);
  };

  const applyUpdatedUser = (updatedUser) => {
    if (!updatedUser) return;
    const targetId = updatedUser.id || updatedUser._id;
    setUsers((prev) =>
      prev.map((item) => ((item.id || item._id) === targetId ? { ...item, ...updatedUser } : item))
    );
  };

  const handleConfirmAction = async (e) => {
    e.preventDefault();
    if (!confirmModal || !isSuperAdmin) return;

    const { type, user: targetUser } = confirmModal;
    const targetId = targetUser.id || targetUser._id;

    if (type === 'DELETE' && !deleteConfirmed) {
      setModalError('Please confirm that you want to soft-delete this citizen account.');
      return;
    }

    setActionLoading(true);
    setModalError('');
    setSuccessMsg('');
    setErrorMsg('');

    try {
      let res;
      if (type === 'DEACTIVATE') {
        res = await api.put(`/admin/users/${targetId}/deactivate`, {
          confirm: true,
          reason: reason.trim(),
        });
      } else if (type === 'ACTIVATE') {
        res = await api.put(`/admin/users/${targetId}/activate`, {
          confirm: true,
          reason: reason.trim(),
        });
      } else if (type === 'DELETE') {
        res = await api.delete(`/admin/users/${targetId}`, {
          data: {
            confirm: true,
            reason: reason.trim(),
          },
        });
      }

      if (res?.data?.user) {
        applyUpdatedUser(res.data.user);
      } else {
        await fetchUsers();
      }

      setSuccessMsg(
        res?.data?.message ||
          (type === 'DEACTIVATE'
            ? `Citizen ${targetUser.name} has been deactivated.`
            : type === 'ACTIVATE'
            ? `Citizen ${targetUser.name} has been reactivated.`
            : `Citizen ${targetUser.name} has been soft-deleted.`)
      );
      setConfirmModal(null);
      setReason('');
      setDeleteConfirmed(false);
    } catch (err) {
      const msg =
        err.response?.data?.error ||
        err.response?.data?.message ||
        'Failed to complete citizen account action.';
      setModalError(msg);
      setErrorMsg(msg);
    } finally {
      setActionLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-extrabold text-white">Registered Citizens Directory</h2>
          <p className="text-xs text-slate-400 mt-1">Directory of registered citizens submitting municipal complaints</p>
        </div>
        <button
          onClick={fetchUsers}
          className="p-2 rounded-xl bg-slate-900 border border-slate-800 text-slate-400 hover:text-white"
          title="Refresh directory"
        >
          <RefreshCw className="w-4 h-4" />
        </button>
      </div>

      {successMsg && (
        <div className="p-3.5 rounded-xl bg-emerald-950/40 border border-emerald-800/60 text-emerald-300 text-xs flex items-center justify-between gap-2">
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
        <div className="p-3.5 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 text-xs flex items-center justify-between gap-2">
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
          <div className="text-center py-20 text-slate-400 text-xs">Loading citizens list...</div>
        ) : users.length === 0 ? (
          <div className="text-center py-20 text-slate-500 text-xs">No registered citizens yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/80 text-slate-400 border-b border-slate-800 font-semibold">
                <tr>
                  <th className="p-3.5">Citizen Name</th>
                  <th className="p-3.5">Email</th>
                  <th className="p-3.5">Username</th>
                  <th className="p-3.5">Mobile Phone</th>
                  <th className="p-3.5">Registration Date</th>
                  <th className="p-3.5">Status</th>
                  <th className="p-3.5">Deactivate</th>
                  <th className="p-3.5">Delete</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {users.map((u) => {
                  const status = getAccountStatus(u);
                  const isActive = status === 'ACTIVE';
                  const isInactive = status === 'INACTIVE';
                  const isDeleted = status === 'DELETED';

                  return (
                    <tr key={u.id || u._id} className="hover:bg-slate-900/40 transition">
                      <td className="p-3.5 font-semibold text-white">{u.name}</td>
                      <td className="p-3.5 text-slate-300 font-mono">{u.email}</td>
                      <td className="p-3.5 text-slate-400 font-mono">{u.username}</td>
                      <td className="p-3.5 text-slate-400">{u.phone || 'N/A'}</td>
                      <td className="p-3.5 text-slate-500">{new Date(u.created_at).toLocaleDateString()}</td>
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
                            onClick={() => openModal('DEACTIVATE', u)}
                            title={isSuperAdmin ? 'Deactivate citizen account' : 'Super Admin privileges required'}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-amber-950/50 text-amber-300 border border-amber-800/70 hover:bg-amber-950 disabled:opacity-40 disabled:cursor-not-allowed transition"
                          >
                            <UserX className="w-3.5 h-3.5" />
                            <span>Deactivate</span>
                          </button>
                        )}
                        {isInactive && (
                          <button
                            type="button"
                            disabled={!isSuperAdmin}
                            onClick={() => openModal('ACTIVATE', u)}
                            title={isSuperAdmin ? 'Reactivate citizen account' : 'Super Admin privileges required'}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-emerald-950/50 text-emerald-300 border border-emerald-800/70 hover:bg-emerald-950 disabled:opacity-40 disabled:cursor-not-allowed transition"
                          >
                            <UserCheck className="w-3.5 h-3.5" />
                            <span>Activate</span>
                          </button>
                        )}
                        {isDeleted && (
                          <span className="text-[11px] text-slate-500 italic">Account Deleted</span>
                        )}
                      </td>
                      <td className="p-3.5">
                        <button
                          type="button"
                          disabled={!isSuperAdmin || isDeleted}
                          onClick={() => openModal('DELETE', u)}
                          title={
                            isDeleted
                              ? 'Account already soft-deleted'
                              : isSuperAdmin
                              ? 'Soft-delete citizen account'
                              : 'Super Admin privileges required'
                          }
                          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-rose-950/50 text-rose-300 border border-rose-800/70 hover:bg-rose-950 disabled:opacity-40 disabled:cursor-not-allowed transition"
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

      {/* Super Admin Confirmation Dialog */}
      {confirmModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-md glass-panel rounded-2xl border border-slate-800 p-6 shadow-2xl relative space-y-4">
            <button
              type="button"
              onClick={closeModal}
              disabled={actionLoading}
              className="absolute top-4 right-4 p-1.5 rounded-lg text-slate-400 hover:text-white"
              aria-label="Close confirmation dialog"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="flex items-start gap-3">
              <div
                className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 border ${
                  confirmModal.type === 'ACTIVATE'
                    ? 'bg-emerald-950/50 border-emerald-800 text-emerald-400'
                    : confirmModal.type === 'DEACTIVATE'
                    ? 'bg-amber-950/50 border-amber-800 text-amber-400'
                    : 'bg-rose-950/50 border-rose-800 text-rose-400'
                }`}
              >
                {confirmModal.type === 'ACTIVATE' ? (
                  <UserCheck className="w-5 h-5" />
                ) : (
                  <AlertTriangle className="w-5 h-5" />
                )}
              </div>
              <div>
                <h3 className="text-base font-bold text-white">
                  {confirmModal.type === 'DEACTIVATE'
                    ? 'Confirm Citizen Account Deactivation'
                    : confirmModal.type === 'ACTIVATE'
                    ? 'Confirm Citizen Account Reactivation'
                    : 'Confirm Citizen Soft Deletion'}
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  {confirmModal.user.name} ({confirmModal.user.email})
                </p>
              </div>
            </div>

            <div
              className={`p-3.5 rounded-xl border text-xs leading-relaxed ${
                confirmModal.type === 'ACTIVATE'
                  ? 'bg-emerald-950/25 border-emerald-800/60 text-emerald-200'
                  : confirmModal.type === 'DEACTIVATE'
                  ? 'bg-amber-950/25 border-amber-800/60 text-amber-200'
                  : 'bg-rose-950/25 border-rose-800/60 text-rose-200'
              }`}
            >
              {confirmModal.type === 'DEACTIVATE' && (
                <ul className="list-disc pl-4 space-y-1">
                  <li>Temporarily disables citizen login access and revokes all active sessions.</li>
                  <li>Profile records, submitted complaints, and departmental workflows remain preserved.</li>
                  <li>Only a Super Admin can reactivate this account later.</li>
                </ul>
              )}
              {confirmModal.type === 'ACTIVATE' && (
                <ul className="list-disc pl-4 space-y-1">
                  <li>Restores login access for this citizen account.</li>
                  <li>Previously invalidated sessions are not restored; the citizen must sign in again.</li>
                </ul>
              )}
              {confirmModal.type === 'DELETE' && (
                <ul className="list-disc pl-4 space-y-1">
                  <li>Performs soft deletion: disables citizen login permanently and revokes all active sessions.</li>
                  <li>All submitted complaints, AI predictions, and departmental tasks remain preserved for accountability.</li>
                  <li>This action cannot be reversed through reactivation.</li>
                </ul>
              )}
            </div>

            {modalError && (
              <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-800 text-rose-300 text-xs flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                <span>{modalError}</span>
              </div>
            )}

            <form onSubmit={handleConfirmAction} className="space-y-4 text-xs">
              <div>
                <label className="block font-semibold text-slate-300 mb-1.5">
                  Administrative Reason / Audit Note (optional)
                </label>
                <textarea
                  rows={2}
                  maxLength={500}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Enter reason for audit log..."
                  className="w-full bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 focus:border-civic-500 outline-none resize-none"
                />
              </div>

              {confirmModal.type === 'DELETE' && (
                <label className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-900/70 border border-slate-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={deleteConfirmed}
                    onChange={(e) => setDeleteConfirmed(e.target.checked)}
                    className="mt-0.5 rounded border-slate-700 bg-slate-950 text-rose-600 focus:ring-rose-500"
                  />
                  <span className="text-slate-300 leading-snug">
                    I confirm as Super Admin that I want to soft-delete this citizen account while preserving all submitted complaints and departmental records.
                  </span>
                </label>
              )}

              <div className="flex items-center justify-end gap-2.5 pt-1">
                <Button type="button" variant="secondary" size="sm" onClick={closeModal} disabled={actionLoading}>
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant={confirmModal.type === 'ACTIVATE' ? 'success' : 'danger'}
                  size="sm"
                  loading={actionLoading}
                  disabled={confirmModal.type === 'DELETE' && !deleteConfirmed}
                >
                  {confirmModal.type === 'DEACTIVATE'
                    ? 'Confirm Deactivate'
                    : confirmModal.type === 'ACTIVATE'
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
