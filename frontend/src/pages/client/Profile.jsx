import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import api from '../../services/api';
import { Button } from '../../components/ui/Button';
import {
  User,
  Mail,
  Phone,
  ShieldCheck,
  KeyRound,
  CheckCircle2,
  AlertCircle,
  UserX,
  Trash2,
  AlertTriangle,
  Lock,
  X,
} from 'lucide-react';

export const ClientProfile = () => {
  const { user, clearLocalSession } = useAuth();
  const navigate = useNavigate();

  // Password Change state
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
  const [modalLoading, setModalLoading] = useState(false);
  const [modalError, setModalError] = useState('');

  const accountStatus = (
    user?.account_status || (user?.active === false ? 'INACTIVE' : 'ACTIVE')
  ).toUpperCase();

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
      setSuccessMsg(res.data.message || 'Password changed successfully.');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
    } catch (err) {
      setErrorMsg(
        err.response?.data?.error || 'Failed to update password. Please check your current password.'
      );
    } finally {
      setLoading(false);
    }
  };

  const openAccountModal = (mode) => {
    setVerifyPassword('');
    setAccountReason('');
    setConfirmChecked(false);
    setDeleteText('');
    setModalError('');
    setActiveModal(mode);
  };

  const closeAccountModal = () => {
    if (modalLoading) return;
    setActiveModal(null);
    setVerifyPassword('');
    setAccountReason('');
    setConfirmChecked(false);
    setDeleteText('');
    setModalError('');
  };

  const handleDeactivateSubmit = async (e) => {
    e.preventDefault();
    setModalError('');

    if (!verifyPassword) {
      setModalError('Please enter your current password to verify your identity.');
      return;
    }
    if (!confirmChecked) {
      setModalError('Please confirm that you want to deactivate your account.');
      return;
    }

    setModalLoading(true);
    try {
      const res = await api.post('/client/account/deactivate', {
        password: verifyPassword,
        confirm: true,
        reason: accountReason.trim(),
      });
      clearLocalSession();
      navigate('/login', {
        replace: true,
        state: {
          accountNotice:
            res.data?.message ||
            'Your account has been deactivated and all active sessions were revoked. Contact Super Admin to reactivate.',
        },
      });
    } catch (err) {
      setModalError(
        err.response?.data?.error ||
          'Failed to deactivate account. Please verify your password and try again.'
      );
    } finally {
      setModalLoading(false);
    }
  };

  const handleDeleteSubmit = async (e) => {
    e.preventDefault();
    setModalError('');

    if (!verifyPassword) {
      setModalError('Please enter your current password to verify your identity.');
      return;
    }
    if (deleteText.trim().toUpperCase() !== 'DELETE') {
      setModalError('Please type DELETE in uppercase to confirm account deletion.');
      return;
    }
    if (!confirmChecked) {
      setModalError('Please acknowledge that submitted complaints remain preserved.');
      return;
    }

    setModalLoading(true);
    try {
      const res = await api.post('/client/account/delete', {
        password: verifyPassword,
        confirm: true,
        confirmation_text: deleteText.trim().toUpperCase(),
        reason: accountReason.trim(),
      });
      clearLocalSession();
      navigate('/login', {
        replace: true,
        state: {
          accountNotice:
            res.data?.message ||
            'Your citizen account has been deleted. All active sessions were revoked and complaint records remain preserved.',
        },
      });
    } catch (err) {
      setModalError(
        err.response?.data?.error ||
          'Failed to delete account. Please verify your password and try again.'
      );
    } finally {
      setModalLoading(false);
    }
  };

  return (
    <div className="max-w-xl mx-auto space-y-6">
      <h2 className="text-xl font-bold text-white">Citizen Profile & Security</h2>

      {/* Account Info Card */}
      <div className="glass-panel p-6 rounded-3xl border border-slate-800 space-y-4 text-xs">
        <div className="flex items-center space-x-4 border-b border-slate-800 pb-4">
          <div className="w-14 h-14 rounded-2xl bg-civic-600/30 border border-civic-500/40 flex items-center justify-center text-civic-400">
            <User className="w-7 h-7" />
          </div>
          <div>
            <h3 className="text-base font-bold text-white">{user?.name}</h3>
            <span className="text-[10px] font-mono uppercase px-2 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-800">
              Verified Citizen
            </span>
          </div>
        </div>

        <div className="space-y-3">
          <div className="flex items-center justify-between p-3 rounded-xl bg-slate-900/60 border border-slate-800">
            <div className="flex items-center space-x-2 text-slate-400">
              <Mail className="w-4 h-4" />
              <span>Email Address</span>
            </div>
            <div className="font-semibold text-slate-200">{user?.email}</div>
          </div>

          <div className="flex items-center justify-between p-3 rounded-xl bg-slate-900/60 border border-slate-800">
            <div className="flex items-center space-x-2 text-slate-400">
              <Phone className="w-4 h-4" />
              <span>Mobile Phone</span>
            </div>
            <div className="font-semibold text-slate-200">{user?.phone || 'Not provided'}</div>
          </div>

          <div className="flex items-center justify-between p-3 rounded-xl bg-slate-900/60 border border-slate-800">
            <div className="flex items-center space-x-2 text-slate-400">
              <ShieldCheck className="w-4 h-4" />
              <span>Account Status</span>
            </div>
            <div
              className={`font-semibold ${
                accountStatus === 'ACTIVE'
                  ? 'text-emerald-400'
                  : accountStatus === 'INACTIVE'
                  ? 'text-amber-400'
                  : 'text-rose-400'
              }`}
            >
              {accountStatus === 'ACTIVE'
                ? 'Active & Authorized'
                : accountStatus === 'INACTIVE'
                ? 'Inactive (Deactivated)'
                : 'Deleted'}
            </div>
          </div>
        </div>
      </div>

      {/* Change Password Card */}
      <div className="glass-panel p-6 rounded-3xl border border-slate-800 space-y-4 text-xs">
        <div className="flex items-center space-x-2 border-b border-slate-800 pb-3">
          <KeyRound className="w-5 h-5 text-amber-400" />
          <h3 className="text-sm font-bold text-white">Update Password</h3>
        </div>

        {successMsg && (
          <div className="p-3 rounded-xl bg-emerald-950/40 border border-emerald-800/60 text-emerald-300 flex items-center space-x-2">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />
            <span>{successMsg}</span>
          </div>
        )}

        {errorMsg && (
          <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{errorMsg}</span>
          </div>
        )}

        <form onSubmit={handleChangePassword} className="space-y-3">
          <div>
            <label className="block text-slate-300 font-semibold mb-1">Current Password</label>
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Enter current password"
              className="w-full bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 focus:border-civic-500 outline-none"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-300 font-semibold mb-1">New Password (min 6 chars)</label>
              <input
                type="password"
                required
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="New password"
                className="w-full bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 focus:border-civic-500 outline-none"
              />
            </div>
            <div>
              <label className="block text-slate-300 font-semibold mb-1">Confirm New Password</label>
              <input
                type="password"
                required
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Repeat new password"
                className="w-full bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 focus:border-civic-500 outline-none"
              />
            </div>
          </div>

          <div className="pt-2">
            <Button type="submit" variant="primary" loading={loading} className="w-full sm:w-auto">
              Save New Password
            </Button>
          </div>
        </form>
      </div>

      {/* Clearly Separated Account Management Section */}
      <div className="glass-panel p-6 rounded-3xl border border-rose-900/50 space-y-5 text-xs">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center space-x-2">
            <AlertTriangle className="w-5 h-5 text-rose-400" />
            <div>
              <h3 className="text-sm font-bold text-white">Account Management</h3>
              <p className="text-[11px] text-slate-400">
                Manage temporary deactivation or permanent account deletion
              </p>
            </div>
          </div>
        </div>

        {/* Option A: Deactivate My Account */}
        <div className="p-4 rounded-2xl bg-amber-950/20 border border-amber-800/50 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
            <div className="space-y-1">
              <h4 className="text-xs font-bold text-amber-300 flex items-center gap-1.5">
                <UserX className="w-4 h-4" />
                <span>Deactivate My Account</span>
              </h4>
              <p className="text-slate-300 leading-relaxed">
                Temporarily disables access to your citizen account and immediately revokes all active sessions. Your profile details and all submitted complaint records remain preserved. Login stays disabled until reactivated by a Super Admin.
              </p>
            </div>
            <button
              type="button"
              onClick={() => openAccountModal('DEACTIVATE')}
              className="shrink-0 inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-amber-600 hover:bg-amber-500 text-white transition"
            >
              <UserX className="w-3.5 h-3.5" />
              <span>Deactivate Account</span>
            </button>
          </div>
        </div>

        {/* Option B: Delete My Account */}
        <div className="p-4 rounded-2xl bg-rose-950/25 border border-rose-800/60 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
            <div className="space-y-1">
              <h4 className="text-xs font-bold text-rose-300 flex items-center gap-1.5">
                <Trash2 className="w-4 h-4" />
                <span>Delete My Account</span>
              </h4>
              <p className="text-slate-300 leading-relaxed">
                Permanently disables your citizen account, removes it from normal citizen access, and revokes all active sessions and tokens.{' '}
                <span className="font-semibold text-white">
                  All submitted complaints, attachments, and ongoing departmental work remain preserved for administrative and departmental accountability.
                </span>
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
      </div>

      {/* Deactivate Confirmation Dialog */}
      {activeModal === 'DEACTIVATE' && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-md glass-panel rounded-2xl border border-slate-800 p-6 shadow-2xl relative space-y-4">
            <button
              type="button"
              onClick={closeAccountModal}
              disabled={modalLoading}
              className="absolute top-4 right-4 p-1.5 rounded-lg text-slate-400 hover:text-white"
              aria-label="Close deactivation dialog"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="flex items-start gap-3">
              <div className="w-10 h-10 rounded-xl bg-amber-950/60 border border-amber-800 flex items-center justify-center text-amber-400 shrink-0">
                <UserX className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-white">Deactivate My Account</h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Temporary account suspension with full record preservation
                </p>
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-amber-950/25 border border-amber-800/60 text-xs text-amber-200 leading-relaxed">
              <ul className="list-disc pl-4 space-y-1">
                <li>Your access will be temporarily disabled and all active sessions will be revoked immediately.</li>
                <li>You will not be able to log in until a Super Admin reactivates your account.</li>
                <li>Your profile data and all submitted complaints remain safely preserved.</li>
              </ul>
            </div>

            {modalError && (
              <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-800 text-rose-300 text-xs flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                <span>{modalError}</span>
              </div>
            )}

            <form onSubmit={handleDeactivateSubmit} className="space-y-3.5 text-xs">
              <div>
                <label className="block font-semibold text-slate-300 mb-1">
                  Verify Current Password <span className="text-rose-400">*</span>
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                  <input
                    type="password"
                    required
                    value={verifyPassword}
                    onChange={(e) => setVerifyPassword(e.target.value)}
                    placeholder="Enter your current password"
                    className="w-full bg-slate-950 text-slate-100 pl-9 pr-3 py-2 rounded-xl border border-slate-800 focus:border-amber-500 outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block font-semibold text-slate-300 mb-1">
                  Reason for Deactivation (optional)
                </label>
                <textarea
                  rows={2}
                  maxLength={500}
                  value={accountReason}
                  onChange={(e) => setAccountReason(e.target.value)}
                  placeholder="Optional note..."
                  className="w-full bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 focus:border-amber-500 outline-none resize-none"
                />
              </div>

              <label className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-900/70 border border-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={confirmChecked}
                  onChange={(e) => setConfirmChecked(e.target.checked)}
                  className="mt-0.5 rounded border-slate-700 bg-slate-950 text-amber-500 focus:ring-amber-500"
                />
                <span className="text-slate-300 leading-snug">
                  I confirm I want to temporarily deactivate my account and sign out across all active sessions.
                </span>
              </label>

              <div className="flex items-center justify-end gap-2.5 pt-1">
                <Button type="button" variant="secondary" size="sm" onClick={closeAccountModal} disabled={modalLoading}>
                  Cancel
                </Button>
                <button
                  type="submit"
                  disabled={modalLoading || !confirmChecked || !verifyPassword}
                  className="inline-flex items-center justify-center px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-amber-600 hover:bg-amber-500 text-white disabled:opacity-50 disabled:cursor-not-allowed transition"
                >
                  {modalLoading ? 'Deactivating...' : 'Confirm Deactivation'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Confirmation Dialog */}
      {activeModal === 'DELETE' && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-md glass-panel rounded-2xl border border-rose-900/70 p-6 shadow-2xl relative space-y-4">
            <button
              type="button"
              onClick={closeAccountModal}
              disabled={modalLoading}
              className="absolute top-4 right-4 p-1.5 rounded-lg text-slate-400 hover:text-white"
              aria-label="Close deletion dialog"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="flex items-start gap-3">
              <div className="w-10 h-10 rounded-xl bg-rose-950/70 border border-rose-800 flex items-center justify-center text-rose-400 shrink-0">
                <Trash2 className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-base font-bold text-white">Delete My Account</h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Permanent citizen access removal (complaints preserved)
                </p>
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-rose-950/30 border border-rose-800/70 text-xs text-rose-200 leading-relaxed">
              <ul className="list-disc pl-4 space-y-1">
                <li>Your account will be disabled and removed from normal citizen access permanently.</li>
                <li>All active sessions and authentication tokens will be revoked immediately, and future logins will be blocked.</li>
                <li>
                  <strong className="text-white">
                    Submitted complaints, attachments, AI records, and assigned departmental responsibilities will remain preserved
                  </strong>{' '}
                  for administrative and departmental accountability.
                </li>
              </ul>
            </div>

            {modalError && (
              <div className="p-3 rounded-xl bg-rose-950/60 border border-rose-800 text-rose-300 text-xs flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                <span>{modalError}</span>
              </div>
            )}

            <form onSubmit={handleDeleteSubmit} className="space-y-3.5 text-xs">
              <div>
                <label className="block font-semibold text-slate-300 mb-1">
                  Enter Your Current Password <span className="text-rose-400">*</span>
                </label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                  <input
                    type="password"
                    required
                    value={verifyPassword}
                    onChange={(e) => setVerifyPassword(e.target.value)}
                    placeholder="Verify current password"
                    className="w-full bg-slate-950 text-slate-100 pl-9 pr-3 py-2 rounded-xl border border-slate-800 focus:border-rose-500 outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block font-semibold text-slate-300 mb-1">
                  Type <code className="px-1.5 py-0.5 rounded bg-slate-900 text-rose-300 font-mono">DELETE</code> to Confirm{' '}
                  <span className="text-rose-400">*</span>
                </label>
                <input
                  type="text"
                  required
                  value={deleteText}
                  onChange={(e) => setDeleteText(e.target.value)}
                  placeholder="Type DELETE"
                  className="w-full bg-slate-950 text-slate-100 px-3 py-2 rounded-xl border border-slate-800 focus:border-rose-500 outline-none font-mono"
                />
              </div>

              <div>
                <label className="block font-semibold text-slate-300 mb-1">
                  Reason for Deletion (optional)
                </label>
                <textarea
                  rows={2}
                  maxLength={500}
                  value={accountReason}
                  onChange={(e) => setAccountReason(e.target.value)}
                  placeholder="Optional reason..."
                  className="w-full bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 focus:border-rose-500 outline-none resize-none"
                />
              </div>

              <label className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-900/70 border border-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={confirmChecked}
                  onChange={(e) => setConfirmChecked(e.target.checked)}
                  className="mt-0.5 rounded border-slate-700 bg-slate-950 text-rose-600 focus:ring-rose-500"
                />
                <span className="text-slate-300 leading-snug">
                  I understand this disables my account permanently and that my submitted complaints remain preserved for administrative and departmental accountability.
                </span>
              </label>

              <div className="flex items-center justify-end gap-2.5 pt-1">
                <Button type="button" variant="secondary" size="sm" onClick={closeAccountModal} disabled={modalLoading}>
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant="danger"
                  size="sm"
                  loading={modalLoading}
                  disabled={!confirmChecked || !verifyPassword || deleteText.trim().toUpperCase() !== 'DELETE'}
                >
                  Confirm Account Deletion
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
