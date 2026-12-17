import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { useTheme } from '../../context/ThemeContext';
import { Button } from '../../components/ui/Button';
import { ShieldAlert, KeyRound, Lock, Eye, EyeOff, CheckCircle2, AlertCircle, LogOut, Sun, Moon } from 'lucide-react';

export const ForcePasswordChange = () => {
  const { user, logout, updateSession } = useAuth();
  const { isLight, toggleColorMode } = useTheme();
  const navigate = useNavigate();

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const hasLength = newPassword.length >= 8;
  const hasUpper = /[A-Z]/.test(newPassword);
  const hasLower = /[a-z]/.test(newPassword);
  const hasDigit = /\d/.test(newPassword);
  const matchesConfirm = confirmPassword.length > 0 && newPassword === confirmPassword;
  const policyValid =
    hasLength && hasUpper && hasLower && hasDigit && matchesConfirm && newPassword !== currentPassword;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    if (!currentPassword) {
      setError('Enter the temporary password sent to your registered department email.');
      return;
    }
    if (newPassword === currentPassword) {
      setError('Your new permanent password cannot match your temporary password.');
      return;
    }
    if (!hasLength || !hasUpper || !hasLower || !hasDigit) {
      setError('Password must be at least 8 characters and include uppercase, lowercase, and a number.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('New password and confirmation do not match.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await api.post('/auth/change-password', {
        current_password: currentPassword,
        new_password: newPassword,
      });

      if (res.data?.token && res.data?.user && updateSession) {
        updateSession(res.data.token, res.data.user);
      }

      setSuccess('Permanent password set successfully! Redirecting to your department dashboard...');
      setTimeout(() => {
        navigate('/department/dashboard', { replace: true });
      }, 900);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to update password. Verify your temporary password.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col items-center justify-center px-4 py-10 relative bg-[var(--color-bg-page)] text-[var(--color-text-primary)]">
      <button
        type="button"
        onClick={toggleColorMode}
        title={isLight ? 'Switch to Dark Mode' : 'Switch to Light Mode'}
        className="absolute top-5 right-5 p-2.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition"
      >
        {isLight ? <Moon className="w-5 h-5" /> : <Sun className="w-5 h-5" />}
      </button>

      <div className="w-full max-w-md glass-panel p-7 sm:p-8 rounded-3xl border border-slate-200 dark:border-slate-800 shadow-2xl">
        <div className="flex items-center gap-3 mb-5">
          <div className="w-11 h-11 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-600 dark:text-amber-400">
            <ShieldAlert className="w-6 h-6" />
          </div>
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-amber-600 dark:text-amber-400">
              Mandatory Security Action
            </p>
            <h1 className="text-xl font-bold text-slate-900 dark:text-white">
              Set Permanent Password
            </h1>
          </div>
        </div>

        <div className="mb-5 p-3.5 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800/60 text-xs text-slate-700 dark:text-slate-300 leading-relaxed">
          Signed in as <strong className="text-slate-900 dark:text-white">{user?.department_name || user?.name || 'Department Account'}</strong>{' '}
          ({user?.department_email || user?.email}). You logged in with a temporary recovery password and must create a new permanent password before accessing department operations.
        </div>

        {error && (
          <div className="mb-4 p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 flex items-start gap-2.5 text-xs text-rose-700 dark:text-rose-300">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        {success && (
          <div className="mb-4 p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 flex items-start gap-2.5 text-xs text-emerald-700 dark:text-emerald-300">
            <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{success}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4 text-xs">
          <div>
            <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
              Temporary Password
            </label>
            <div className="relative">
              <KeyRound className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
              <input
                type={showCurrent ? 'text' : 'password'}
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                required
                placeholder="Enter temporary password from email"
                className="w-full bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 pl-10 pr-10 py-2.5 rounded-xl border border-slate-300 dark:border-slate-800 focus:border-civic-500 focus:ring-1 focus:ring-civic-500 outline-none text-sm"
              />
              <button
                type="button"
                onClick={() => setShowCurrent((v) => !v)}
                className="absolute right-3 top-2.5 text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                aria-label="Toggle temporary password visibility"
              >
                {showCurrent ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div>
            <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
              New Permanent Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
              <input
                type={showNew ? 'text' : 'password'}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
                placeholder="At least 8 characters"
                className="w-full bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 pl-10 pr-10 py-2.5 rounded-xl border border-slate-300 dark:border-slate-800 focus:border-civic-500 focus:ring-1 focus:ring-civic-500 outline-none text-sm"
              />
              <button
                type="button"
                onClick={() => setShowNew((v) => !v)}
                className="absolute right-3 top-2.5 text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                aria-label="Toggle new password visibility"
              >
                {showNew ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <div>
            <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
              Confirm Permanent Password
            </label>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
              <input
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
                placeholder="Re-enter permanent password"
                className="w-full bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 pl-10 pr-4 py-2.5 rounded-xl border border-slate-300 dark:border-slate-800 focus:border-civic-500 focus:ring-1 focus:ring-civic-500 outline-none text-sm"
              />
            </div>
          </div>

          <ul className="space-y-1 p-3 rounded-xl bg-slate-100 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-400">
            <li className={hasLength ? 'text-emerald-600 dark:text-emerald-400 font-semibold' : ''}>
              {hasLength ? '✓' : '•'} Minimum 8 characters
            </li>
            <li className={hasUpper && hasLower ? 'text-emerald-600 dark:text-emerald-400 font-semibold' : ''}>
              {hasUpper && hasLower ? '✓' : '•'} Includes uppercase and lowercase letters
            </li>
            <li className={hasDigit ? 'text-emerald-600 dark:text-emerald-400 font-semibold' : ''}>
              {hasDigit ? '✓' : '•'} Includes at least one number
            </li>
            <li className={matchesConfirm ? 'text-emerald-600 dark:text-emerald-400 font-semibold' : ''}>
              {matchesConfirm ? '✓' : '•'} Matches confirmation field
            </li>
          </ul>

          <div className="flex items-center gap-3 pt-1">
            <Button
              type="submit"
              variant="primary"
              disabled={!policyValid}
              loading={submitting}
              className="flex-1 py-2.5 text-sm font-semibold"
            >
              Save Permanent Password
            </Button>
            <button
              type="button"
              onClick={logout}
              className="px-3.5 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 flex items-center gap-1.5"
            >
              <LogOut className="w-4 h-4" /> Sign Out
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

export default ForcePasswordChange;
