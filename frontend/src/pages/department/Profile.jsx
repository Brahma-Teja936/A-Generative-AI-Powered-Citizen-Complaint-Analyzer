import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import api from '../../services/api';
import { Button } from '../../components/ui/Button';
import {
  Building2,
  Mail,
  UserCheck,
  KeyRound,
  CheckCircle2,
  AlertCircle,
  UserX,
  Trash2,
  AlertTriangle,
  Lock,
  X,
} from 'lucide-react';

export const DepartmentProfile = () => {
  const { user, clearLocalSession } = useAuth();
  const { theme, palette } = useDepartmentTheme();
  const navigate = useNavigate();

  const departmentName = user?.department_name || user?.name || theme.name;
  const departmentEmail = user?.officer_email || user?.department_email || user?.email || '';
  const isOfficer = user?.actor_type === 'DEPARTMENT_OFFICER';

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [successMsg, setSuccessMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  // Account Management modal state: null | 'DEACTIVATE' | 'DELETE'
  const [activeModal, setActiveModal] = useState(null);
  const [verifyPassword, setVerifyPassword] = useState('');
  const [accountReason, setAccountReason] = useState('');
  const [confirmChecked, setConfirmChecked] = useState(false);
  const [deleteText, setDeleteText] = useState('');
  const [activeTasks, setActiveTasks] = useState([]);
  const [modalLoading, setModalLoading] = useState(false);
  const [modalError, setModalError] = useState('');

  const handleChangePassword = async (e) => {
    e.preventDefault();
    setSuccessMsg('');
    setErrorMsg('');

    if (newPassword !== confirmPassword) {
      setErrorMsg('New passwords do not match.');
      return;
    }

    if (newPassword.length < 6) {
      setErrorMsg('New password must be at least 6 characters long.');
      return;
    }

    setLoading(true);
    try {
      const res = await api.post('/auth/change-password', {
        current_password: currentPassword,
        new_password: newPassword,
      });
      setSuccessMsg(res.data.message || 'Department password updated successfully.');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
    } catch (err) {
      setErrorMsg(err.response?.data?.error || 'Failed to update password. Check current password.');
    } finally {
      setLoading(false);
    }
  };

  const openAccountModal = async (mode) => {
    setVerifyPassword('');
    setAccountReason('');
    setConfirmChecked(false);
    setDeleteText('');
    setModalError('');
    setActiveTasks([]);
    setActiveModal(mode);
    try {
      const res = await api.get('/department/account/active-assignments');
      setActiveTasks(res.data?.active_tasks || []);
    } catch {
      // ignore if unavailable
    }
  };

  const closeAccountModal = () => {
    if (modalLoading) return;
    setActiveModal(null);
    setModalError('');
  };

  const handleDeactivateSubmit = async (e) => {
    e.preventDefault();
    setModalError('');
    if (!verifyPassword) {
      setModalError('Please enter your current password.');
      return;
    }
    if (!confirmChecked) {
      setModalError('Please confirm temporary account deactivation.');
      return;
    }
    setModalLoading(true);
    try {
      const res = await api.post('/department/account/deactivate', {
        password: verifyPassword,
        confirm: true,
        reason: accountReason.trim(),
      });
      clearLocalSession();
      navigate('/department/login', {
        replace: true,
        state: {
          accountNotice:
            res.data?.message ||
            'Your department account has been deactivated and all active sessions were revoked.',
        },
      });
    } catch (err) {
      setModalError(err.response?.data?.error || 'Failed to deactivate account. Check your password.');
    } finally {
      setModalLoading(false);
    }
  };

  const handleDeleteSubmit = async (e) => {
    e.preventDefault();
    setModalError('');
    if (!verifyPassword) {
      setModalError('Please enter your current password.');
      return;
    }
    if (!accountReason.trim()) {
      setModalError('Please enter a deletion reason.');
      return;
    }
    if (deleteText.trim().toUpperCase() !== 'DELETE') {
      setModalError('Please type DELETE to confirm account deletion.');
      return;
    }
    if (!confirmChecked) {
      setModalError('Please confirm that historical records and assignments remain preserved.');
      return;
    }
    setModalLoading(true);
    try {
      const res = await api.post('/department/account/delete', {
        password: verifyPassword,
        confirm: true,
        confirmation_text: deleteText.trim().toUpperCase(),
        reason: accountReason.trim(),
      });
      clearLocalSession();
      navigate('/department/login', {
        replace: true,
        state: {
          accountNotice:
            res.data?.message ||
            'Your department account has been deleted. Historical records and assignments remain preserved.',
        },
      });
    } catch (err) {
      setModalError(err.response?.data?.error || 'Failed to delete account. Check your password.');
    } finally {
      setModalLoading(false);
    }
  };

  return (
    <div className="max-w-2xl mx-auto space-y-6">
      <div className="dept-header-banner rounded-3xl p-5">
        <h2 className="text-xl font-bold" style={{ color: palette.textPrimary }}>
          Department Operations Profile
        </h2>
        <p className="text-xs mt-1" style={{ color: palette.textSecondary }}>
          Official credentials and active theme identity for {departmentName}
        </p>
      </div>

      {/* Info Card */}
      <div className="dept-panel p-6 rounded-3xl space-y-4 text-xs">
        <div
          className="flex items-center space-x-4 border-b pb-4"
          style={{ borderColor: palette.border }}
        >
          <div
            className="w-14 h-14 rounded-2xl flex items-center justify-center shrink-0 shadow-md"
            style={{
              backgroundColor: theme.primary,
              color: theme.onPrimary,
              boxShadow: `0 10px 22px -8px rgba(${theme.primaryRgb}, 0.5)`,
            }}
          >
            <Building2 className="w-7 h-7" />
          </div>
          <div>
            <h3 className="text-base font-bold" style={{ color: palette.textPrimary }}>
              {isOfficer ? `${user?.officer_name} (${departmentName})` : departmentName}
            </h3>
            <span
              className="inline-block mt-1 text-[10px] font-mono uppercase px-2 py-0.5 rounded border"
              style={{
                backgroundColor: palette.badgeBg,
                color: palette.badgeText,
                borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
              }}
            >
              {isOfficer ? `${user?.officer_role || 'Department Officer'} • ${user?.employee_id || ''}` : theme.unitLabel}
            </span>
          </div>
        </div>

        <div className="space-y-3">
          <div
            className="flex items-center justify-between p-3 rounded-xl border"
            style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
          >
            <div className="flex items-center space-x-2" style={{ color: palette.textMuted }}>
              <Mail className="w-4 h-4" />
              <span>{isOfficer ? 'Registered Officer Email' : 'Official Department Email'}</span>
            </div>
            <div className="font-semibold" style={{ color: palette.textPrimary }}>
              {departmentEmail}
            </div>
          </div>

          <div
            className="flex items-center justify-between p-3 rounded-xl border"
            style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
          >
            <div className="flex items-center space-x-2" style={{ color: palette.textMuted }}>
              <UserCheck className="w-4 h-4" />
              <span>Username</span>
            </div>
            <div className="font-mono" style={{ color: palette.textPrimary }}>
              {user?.username}
            </div>
          </div>

          <div
            className="p-3 rounded-xl border"
            style={{
              backgroundColor: palette.subtleBg,
              borderColor: palette.border,
              color: palette.textSecondary,
            }}
          >
            <span className="font-semibold" style={{ color: palette.textPrimary }}>
              Description:{' '}
            </span>
            {user?.description || 'Municipal Department Operations Unit'}
          </div>
        </div>
      </div>

      {/* Change Password Card */}
      <div className="dept-panel p-6 rounded-3xl space-y-4 text-xs">
        <div
          className="flex items-center space-x-2 border-b pb-3"
          style={{ borderColor: palette.border }}
        >
          <KeyRound className="w-5 h-5" style={{ color: theme.accent }} />
          <h3 className="text-sm font-bold" style={{ color: palette.textPrimary }}>
            Change Department Password
          </h3>
        </div>

        {successMsg && (
          <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/40 text-emerald-500 flex items-center space-x-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{successMsg}</span>
          </div>
        )}

        {errorMsg && (
          <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/40 text-rose-500 flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        <form onSubmit={handleChangePassword} className="space-y-3">
          <div>
            <label className="block font-semibold mb-1" style={{ color: palette.textSecondary }}>
              Current Password
            </label>
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Enter current password"
              className="dept-input w-full p-2.5 rounded-xl outline-none"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-semibold mb-1" style={{ color: palette.textSecondary }}>
                New Password (min 6 chars)
              </label>
              <input
                type="password"
                required
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="New password"
                className="dept-input w-full p-2.5 rounded-xl outline-none"
              />
            </div>
            <div>
              <label className="block font-semibold mb-1" style={{ color: palette.textSecondary }}>
                Confirm New Password
              </label>
              <input
                type="password"
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Confirm new password"
                className="dept-input w-full p-2.5 rounded-xl outline-none"
              />
            </div>
          </div>

          <div className="pt-2">
            <Button type="submit" variant="department" loading={loading} className="w-full sm:w-auto">
              Save New Department Password
            </Button>
          </div>
        </form>
      </div>

      {/* Separated Account Management Section */}
      <div className="dept-panel p-6 rounded-3xl space-y-4 text-xs border border-rose-500/30">
        <div
          className="flex items-center space-x-2 border-b pb-3"
          style={{ borderColor: palette.border }}
        >
          <AlertTriangle className="w-5 h-5 text-rose-500" />
          <div>
            <h3 className="text-sm font-bold" style={{ color: palette.textPrimary }}>
              Account Management
            </h3>
            <p className="text-[11px]" style={{ color: palette.textMuted }}>
              Temporarily deactivate or permanently soft-delete your officer account
            </p>
          </div>
        </div>

        {/* Deactivate My Account */}
        <div className="p-4 rounded-2xl border border-amber-500/30 bg-amber-500/5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-1">
            <h4 className="font-bold text-amber-500 flex items-center gap-1.5">
              <UserX className="w-4 h-4" />
              <span>Deactivate My Account</span>
            </h4>
            <p style={{ color: palette.textSecondary }}>
              Temporarily disables your login and revokes all active sessions until Super Admin reactivates it. Active complaint tasks are safely routed to the departmental queue, and all historical departmental activities remain preserved.
            </p>
          </div>
          <button
            type="button"
            onClick={() => openAccountModal('DEACTIVATE')}
            className="shrink-0 inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-amber-600 hover:bg-amber-500 text-white transition"
          >
            <UserX className="w-3.5 h-3.5" />
            <span>Deactivate My Account</span>
          </button>
        </div>

        {/* Delete My Account */}
        <div className="p-4 rounded-2xl border border-rose-500/30 bg-rose-500/5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-1">
            <h4 className="font-bold text-rose-500 flex items-center gap-1.5">
              <Trash2 className="w-4 h-4" />
              <span>Delete My Account</span>
            </h4>
            <p style={{ color: palette.textSecondary }}>
              Permanently removes your login access via soft deletion and revokes all active sessions. Historical departmental activities, complaint assignments, and audit logs remain preserved for accountability.
            </p>
          </div>
          <Button
            type="button"
            variant="danger"
            size="sm"
            onClick={() => openAccountModal('DELETE')}
            className="shrink-0"
          >
            <Trash2 className="w-3.5 h-3.5 mr-1.5" />
            <span>Delete My Account</span>
          </Button>
        </div>
      </div>

      {/* Confirmation Modal */}
      {activeModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4" role="dialog" aria-modal="true">
          <div className="max-w-md w-full glass-panel p-6 rounded-2xl border border-slate-800 shadow-2xl relative space-y-4 text-xs">
            <button
              type="button"
              onClick={closeAccountModal}
              disabled={modalLoading}
              className="absolute top-4 right-4 p-1.5 rounded-lg text-slate-400 hover:text-white"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="flex items-start gap-3">
              <div
                className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 border ${
                  activeModal === 'DEACTIVATE'
                    ? 'bg-amber-950/50 border-amber-800 text-amber-400'
                    : 'bg-rose-950/50 border-rose-800 text-rose-400'
                }`}
              >
                {activeModal === 'DEACTIVATE' ? <UserX className="w-5 h-5" /> : <Trash2 className="w-5 h-5" />}
              </div>
              <div>
                <h3 className="text-base font-bold text-white">
                  {activeModal === 'DEACTIVATE' ? 'Deactivate My Account' : 'Delete My Account'}
                </h3>
                <p className="text-slate-400 mt-0.5">{departmentName}</p>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-slate-900/70 border border-slate-800 text-slate-300 space-y-1">
              {activeTasks.length > 0 && (
                <div className="text-amber-300 font-semibold">
                  Note: {activeTasks.length} active task(s) ({activeTasks.map((t) => t.complaint_id).join(', ')}) will be moved to the departmental unassigned queue and Super Admin will be notified.
                </div>
              )}
              <div>
                {activeModal === 'DEACTIVATE'
                  ? 'Your account will remain inactive until reactivated by a Super Admin. All active sessions will be revoked.'
                  : 'Your account will be soft-deleted and cannot be logged into again. All historical departmental activities, complaint assignments, and audit logs remain preserved.'}
              </div>
            </div>

            {modalError && (
              <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-800 text-rose-300 flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                <span>{modalError}</span>
              </div>
            )}

            <form
              onSubmit={activeModal === 'DEACTIVATE' ? handleDeactivateSubmit : handleDeleteSubmit}
              className="space-y-3"
            >
              <div>
                <label className="block font-semibold text-slate-300 mb-1">Verify Current Password</label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                  <input
                    type="password"
                    required
                    value={verifyPassword}
                    onChange={(e) => setVerifyPassword(e.target.value)}
                    placeholder="Enter current password"
                    className="w-full bg-slate-950 text-slate-100 pl-9 pr-3 py-2 rounded-xl border border-slate-800 outline-none"
                  />
                </div>
              </div>

              {activeModal === 'DELETE' && (
                <div>
                  <label className="block font-semibold text-slate-300 mb-1">
                    Type <code className="text-rose-300 font-mono">DELETE</code> to Confirm
                  </label>
                  <input
                    type="text"
                    required
                    value={deleteText}
                    onChange={(e) => setDeleteText(e.target.value)}
                    placeholder="DELETE"
                    className="w-full bg-slate-950 text-slate-100 px-3 py-2 rounded-xl border border-slate-800 font-mono outline-none"
                  />
                </div>
              )}

              <div>
                <label className="block font-semibold text-slate-300 mb-1">
                  {activeModal === 'DELETE' ? 'Deletion Reason (required)' : 'Reason (optional)'}
                </label>
                <textarea
                  rows={2}
                  required={activeModal === 'DELETE'}
                  value={accountReason}
                  onChange={(e) => setAccountReason(e.target.value)}
                  placeholder="Enter reason..."
                  className="w-full bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 outline-none resize-none"
                />
              </div>

              <label className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-900/70 border border-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={confirmChecked}
                  onChange={(e) => setConfirmChecked(e.target.checked)}
                  className="mt-0.5 rounded border-slate-700 bg-slate-950"
                />
                <span className="text-slate-300">
                  {activeModal === 'DEACTIVATE'
                    ? 'I confirm temporary deactivation of my officer account.'
                    : 'I understand my login access will be permanently disabled and all departmental records remain preserved.'}
                </span>
              </label>

              <div className="flex justify-end gap-2 pt-1">
                <Button type="button" variant="secondary" size="sm" onClick={closeAccountModal} disabled={modalLoading}>
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant="danger"
                  size="sm"
                  loading={modalLoading}
                  disabled={
                    !confirmChecked ||
                    !verifyPassword ||
                    (activeModal === 'DELETE' && (deleteText.trim().toUpperCase() !== 'DELETE' || !accountReason.trim()))
                  }
                >
                  {activeModal === 'DEACTIVATE' ? 'Confirm Deactivation' : 'Confirm Account Deletion'}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
