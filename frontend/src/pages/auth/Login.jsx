import React, { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import api from '../../services/api';
import { Button } from '../../components/ui/Button';
import { Shield, ShieldAlert, Building2, User, Lock, Mail, AlertCircle, KeyRound, CheckCircle2, X } from 'lucide-react';

export const Login = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  // Mode: 'CLIENT' | 'ADMIN' | 'DEPARTMENT'
  const [loginMode, setLoginMode] = useState(() => {
    if (location.pathname.includes('admin')) return 'ADMIN';
    if (location.pathname.includes('department') || location.pathname.includes('dept')) return 'DEPARTMENT';
    return 'CLIENT';
  });
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(() => location.state?.accountNotice || null);
  const [loading, setLoading] = useState(false);

  // Forgot Password Modal state (DEPARTMENT mode)
  const [forgotOpen, setForgotOpen] = useState(false);
  const [recoveryEmail, setRecoveryEmail] = useState('');
  const [recoveryMessage, setRecoveryMessage] = useState('');
  const [recoverySubmitting, setRecoverySubmitting] = useState(false);
  const [recoveryError, setRecoveryError] = useState('');
  const [recoverySuccess, setRecoverySuccess] = useState('');

  const openForgotModal = () => {
    setRecoveryError('');
    setRecoverySuccess('');
    setRecoveryEmail(identifier.includes('@') ? identifier : '');
    setRecoveryMessage('');
    setForgotOpen(true);
  };

  const handleRecoverySubmit = async (e) => {
    e.preventDefault();
    setRecoveryError('');
    setRecoverySuccess('');
    setRecoverySubmitting(true);
    try {
      const res = await api.post('/auth/department/forgot-password', {
        email: recoveryEmail,
        message: recoveryMessage,
      });
      setRecoverySuccess(
        res.data?.message ||
          'Recovery request submitted. If your email matches a registered department account, Super Admin has been notified.'
      );
      setRecoveryMessage('');
    } catch (err) {
      setRecoveryError(
        err.response?.data?.error || 'Could not submit recovery request. Please check your details and try again.'
      );
    } finally {
      setRecoverySubmitting(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      let endpoint = '/auth/login';
      if (loginMode === 'ADMIN') endpoint = '/auth/admin/login';
      if (loginMode === 'DEPARTMENT') endpoint = '/auth/department/login';

      const user = await login(identifier, password, endpoint);

      // Route based on authenticated role
      if (user.role === 'SUPER_ADMIN' || user.role === 'ADMIN') {
        navigate('/admin/dashboard');
      } else if (user.role === 'DEPARTMENT') {
        navigate(user.must_change_password ? '/department/force-password-change' : '/department/dashboard');
      } else {
        navigate('/client/dashboard');
      }
    } catch (err) {
      setError(err.response?.data?.error || 'Authentication failed. Check your credentials.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 flex flex-col justify-center items-center p-4 relative overflow-hidden">
      {/* Background ambient lighting */}
      <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-civic-600/10 rounded-full blur-3xl pointer-events-none" />
      <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-rose-600/10 rounded-full blur-3xl pointer-events-none" />

      <div className="max-w-md w-full glass-panel p-8 rounded-3xl border border-slate-800 shadow-2xl relative z-10">
        {/* Header */}
        <div className="text-center mb-6">
          <div className="inline-flex items-center justify-center w-14 h-14 rounded-2xl bg-gradient-to-tr from-civic-600 to-rose-600 shadow-xl shadow-civic-950/50 mb-3">
            <Shield className="w-8 h-8 text-white" />
          </div>
          <h2 className="text-2xl font-extrabold tracking-tight text-white">CIVIC<span className="text-civic-400">AI</span></h2>
          <p className="text-xs text-slate-400 mt-1">
            Multilingual Citizen Complaint & Emergency Response System
          </p>
        </div>

        {/* Role Selector Tabs */}
        <div className="grid grid-cols-3 gap-1 bg-slate-900/90 p-1 rounded-xl border border-slate-800 mb-6 text-xs font-semibold">
          <button
            type="button"
            onClick={() => { setLoginMode('CLIENT'); setError(null); }}
            className={`py-2 rounded-lg flex items-center justify-center space-x-1.5 transition ${
              loginMode === 'CLIENT' ? 'bg-civic-600 text-white shadow' : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white'
            }`}
          >
            <User className="w-3.5 h-3.5" />
            <span>Citizen</span>
          </button>
          <button
            type="button"
            onClick={() => { setLoginMode('ADMIN'); setError(null); }}
            className={`py-2 rounded-lg flex items-center justify-center space-x-1.5 transition ${
              loginMode === 'ADMIN' ? 'bg-rose-600 text-white shadow' : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white'
            }`}
          >
            <ShieldAlert className="w-3.5 h-3.5" />
            <span>Admin</span>
          </button>
          <button
            type="button"
            onClick={() => { setLoginMode('DEPARTMENT'); setError(null); }}
            className={`py-2 rounded-lg flex items-center justify-center space-x-1.5 transition ${
              loginMode === 'DEPARTMENT' ? 'bg-indigo-600 text-white shadow' : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white'
            }`}
          >
            <Building2 className="w-3.5 h-3.5" />
            <span>Dept</span>
          </button>
        </div>

        {notice && (
          <div className="mb-4 p-3 rounded-xl bg-amber-950/50 border border-amber-800/60 flex items-center space-x-2 text-xs text-amber-200">
            <CheckCircle2 className="w-4 h-4 shrink-0 text-amber-400" />
            <span>{notice}</span>
          </div>
        )}

        {error && (
          <div className="mb-4 p-3 rounded-xl bg-rose-950/50 border border-rose-900/60 flex items-center space-x-2 text-xs text-rose-300">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>{error}</span>
          </div>
        )}

        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-4 text-xs">
          <div>
            <label className="block text-slate-300 font-medium mb-1.5">
              {loginMode === 'DEPARTMENT' ? 'Department Email or Username' : 'Email or Username'}
            </label>
            <div className="relative">
              <Mail className="w-4 h-4 text-slate-500 absolute left-3 top-3" />
              <input
                type="text"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder={loginMode === 'ADMIN' ? 'superadmin / admin@civicai.gov' : 'user@example.com'}
                className="w-full bg-slate-950 text-slate-100 pl-10 pr-4 py-2.5 rounded-xl border border-slate-800 focus:border-civic-500 focus:ring-1 focus:ring-civic-500 outline-none text-sm transition"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="block text-slate-300 font-medium">Password</label>
              {loginMode === 'DEPARTMENT' && (
                <button
                  type="button"
                  onClick={openForgotModal}
                  className="text-civic-400 hover:text-civic-300 font-semibold inline-flex items-center gap-1 transition"
                >
                  <KeyRound className="w-3 h-3" />
                  Forgot Password?
                </button>
              )}
            </div>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-3" />
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full bg-slate-950 text-slate-100 pl-10 pr-4 py-2.5 rounded-xl border border-slate-800 focus:border-civic-500 focus:ring-1 focus:ring-civic-500 outline-none text-sm transition"
              />
            </div>
          </div>

          <Button
            type="submit"
            variant={loginMode === 'ADMIN' ? 'danger' : (loginMode === 'DEPARTMENT' ? 'primary' : 'primary')}
            className="w-full py-2.5 text-sm font-semibold"
            loading={loading}
          >
            Sign In as {loginMode === 'CLIENT' ? 'Citizen' : (loginMode === 'ADMIN' ? 'Administrator' : 'Department Officer')}
          </Button>
        </form>

        {/* Register link for citizens */}
        {loginMode === 'CLIENT' && (
          <div className="mt-6 text-center text-xs text-slate-400">
            Don't have a citizen account?{' '}
            <Link to="/register" className="text-civic-400 hover:text-civic-300 font-semibold underline">
              Register now
            </Link>
          </div>
        )}

        <div className="mt-6 pt-4 border-t border-slate-800/80 text-center text-[10px] text-slate-500">
          CivicAI Municipal Gov Platform &bull; Secured with JWT & bcrypt
        </div>
      </div>

      {/* Department Forgot Password Request Modal */}
      {forgotOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/75 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="dept-recovery-modal-title"
        >
          <div className="w-full max-w-md glass-panel rounded-2xl border border-slate-200 dark:border-slate-800 p-6 shadow-2xl relative bg-white dark:bg-slate-900">
            <button
              type="button"
              onClick={() => setForgotOpen(false)}
              className="absolute top-4 right-4 p-1.5 rounded-lg text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-white"
              aria-label="Close modal"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-600 dark:text-indigo-400">
                <KeyRound className="w-5 h-5" />
              </div>
              <div>
                <h3 id="dept-recovery-modal-title" className="text-base font-bold text-slate-900 dark:text-white">
                  Department Password Recovery
                </h3>
                <p className="text-[11px] text-slate-600 dark:text-slate-400">
                  Request Super Admin verification & temporary credential reset
                </p>
              </div>
            </div>

            {recoveryError && (
              <div className="mb-4 p-3 rounded-xl bg-rose-50 dark:bg-rose-950/50 border border-rose-200 dark:border-rose-800 flex items-start gap-2 text-xs text-rose-700 dark:text-rose-300">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{recoveryError}</span>
              </div>
            )}

            {recoverySuccess && (
              <div className="mb-4 p-3.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 flex items-start gap-2.5 text-xs text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold">Request Submitted</p>
                  <p className="mt-1 leading-relaxed">{recoverySuccess}</p>
                </div>
              </div>
            )}

            <form onSubmit={handleRecoverySubmit} className="space-y-4 text-xs">
              <div>
                <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
                  Registered Official Department Email
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                  <input
                    type="email"
                    required
                    value={recoveryEmail}
                    onChange={(e) => setRecoveryEmail(e.target.value)}
                    placeholder="department@civicai.gov"
                    className="w-full bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 pl-10 pr-3 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 focus:border-civic-500 focus:ring-1 focus:ring-civic-500 outline-none text-sm"
                  />
                </div>
              </div>

              <div>
                <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
                  Reason / Verification Context
                </label>
                <textarea
                  required
                  minLength={10}
                  maxLength={1000}
                  rows={3}
                  value={recoveryMessage}
                  onChange={(e) => setRecoveryMessage(e.target.value)}
                  placeholder="Explain why a password reset is needed (e.g., locked out, officer handover)..."
                  className="w-full bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 p-3 rounded-xl border border-slate-300 dark:border-slate-700 focus:border-civic-500 focus:ring-1 focus:ring-civic-500 outline-none text-sm resize-none"
                />
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={() => setForgotOpen(false)}
                  className="px-4 py-2 rounded-xl border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 font-medium"
                >
                  Close
                </button>
                <Button
                  type="submit"
                  variant="primary"
                  loading={recoverySubmitting}
                  className="px-4 py-2 font-semibold"
                >
                  Submit Request
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
