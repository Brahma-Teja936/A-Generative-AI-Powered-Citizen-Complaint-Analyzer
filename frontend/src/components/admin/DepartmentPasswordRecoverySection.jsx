import React, { useState, useEffect, useCallback } from 'react';
import api from '../../services/api';
import { RecoveryBadge } from '../ui/Badge';
import { Button } from '../ui/Button';
import {
  KeyRound,
  RefreshCw,
  ShieldCheck,
  XCircle,
  Send,
  Eye,
  X,
  AlertCircle,
  CheckCircle2,
  Clock,
  MailWarning,
  History,
} from 'lucide-react';

const STATUS_FILTERS = [
  { key: 'ALL', label: 'All' },
  { key: 'Pending Verification', label: 'Pending' },
  { key: 'Under Review', label: 'Under Review' },
  { key: 'Verified', label: 'Verified' },
  { key: 'Rejected', label: 'Rejected' },
  { key: 'Password Reset Completed', label: 'Completed' },
];

export const DepartmentPasswordRecoverySection = () => {
  const [requests, setRequests] = useState([]);
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [actionMsg, setActionMsg] = useState('');

  // Detail / Verification modal state
  const [selectedReq, setSelectedReq] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [busyAction, setBusyAction] = useState('');

  // Verification form fields
  const [verifiedEmail, setVerifiedEmail] = useState('');
  const [verifiedUsername, setVerifiedUsername] = useState('');
  const [verificationCode, setVerificationCode] = useState('');
  const [verificationNotes, setVerificationNotes] = useState('');
  const [rejectionReason, setRejectionReason] = useState('');

  const fetchRequests = useCallback(async (filter = statusFilter) => {
    setLoading(true);
    setError('');
    try {
      const params = filter && filter !== 'ALL' ? { status: filter } : {};
      const res = await api.get('/admin/password-recovery', { params });
      setRequests(res.data?.requests || []);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to load department password recovery requests.');
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    fetchRequests(statusFilter);
  }, [statusFilter, fetchRequests]);

  const openDetailModal = async (requestId) => {
    setDetailLoading(true);
    setError('');
    setActionMsg('');
    try {
      const res = await api.get(`/admin/password-recovery/${requestId}`);
      const reqDoc = res.data?.request;
      setSelectedReq(reqDoc);
      setVerifiedEmail(reqDoc?.department_email || '');
      setVerifiedUsername('');
      setVerificationCode('');
      setVerificationNotes('');
      setRejectionReason('');
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to load recovery request details.');
    } finally {
      setDetailLoading(false);
    }
  };

  const handleStartReview = async () => {
    if (!selectedReq) return;
    setBusyAction('review');
    setError('');
    setActionMsg('');
    try {
      const res = await api.post(`/admin/password-recovery/${selectedReq.request_id}/review`);
      setSelectedReq(res.data?.request || selectedReq);
      setActionMsg(res.data?.message || 'Verification code dispatched to official department email.');
      fetchRequests(statusFilter);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to issue verification code.');
    } finally {
      setBusyAction('');
    }
  };

  const handleVerify = async (e) => {
    e.preventDefault();
    if (!selectedReq) return;
    setBusyAction('verify');
    setError('');
    setActionMsg('');
    try {
      const res = await api.post(`/admin/password-recovery/${selectedReq.request_id}/verify`, {
        verified_email: verifiedEmail,
        verified_username: verifiedUsername,
        verification_code: verificationCode,
        verification_notes: verificationNotes,
      });
      setSelectedReq(res.data?.request || selectedReq);
      setActionMsg(res.data?.message || 'Department identity verified successfully.');
      setVerificationCode('');
      fetchRequests(statusFilter);
    } catch (err) {
      setError(err.response?.data?.error || 'Verification failed. Check email, username, and code.');
    } finally {
      setBusyAction('');
    }
  };

  const handleReject = async () => {
    if (!selectedReq) return;
    setBusyAction('reject');
    setError('');
    setActionMsg('');
    try {
      const res = await api.post(`/admin/password-recovery/${selectedReq.request_id}/reject`, {
        reason: rejectionReason,
      });
      setSelectedReq(res.data?.request || selectedReq);
      setActionMsg(res.data?.message || 'Recovery request rejected.');
      fetchRequests(statusFilter);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to reject request.');
    } finally {
      setBusyAction('');
    }
  };

  const handleResetPassword = async () => {
    if (!selectedReq) return;
    setBusyAction('reset');
    setError('');
    setActionMsg('');
    try {
      const res = await api.post(`/admin/password-recovery/${selectedReq.request_id}/reset-password`);
      setSelectedReq(res.data?.request || selectedReq);
      setActionMsg(res.data?.message || 'Department password reset completed.');
      fetchRequests(statusFilter);
    } catch (err) {
      setError(err.response?.data?.error || 'Password reset failed.');
    } finally {
      setBusyAction('');
    }
  };

  const handleRetryEmail = async () => {
    if (!selectedReq) return;
    setBusyAction('retry');
    setError('');
    setActionMsg('');
    try {
      const res = await api.post(`/admin/password-recovery/${selectedReq.request_id}/retry-email`);
      setSelectedReq(res.data?.request || selectedReq);
      setActionMsg(res.data?.message || 'Temporary password email retry processed.');
      fetchRequests(statusFilter);
    } catch (err) {
      setError(err.response?.data?.error || 'Failed to retry email delivery.');
    } finally {
      setBusyAction('');
    }
  };

  return (
    <div className="glass-panel p-6 rounded-3xl border border-slate-200 dark:border-slate-800">
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 mb-5">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-600 dark:text-amber-400">
            <KeyRound className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-base font-bold text-slate-900 dark:text-white">
              Department Password Recovery Requests
            </h3>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Verify department identity before issuing a temporary credential reset
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap gap-1 bg-slate-100 dark:bg-slate-900/90 p-1 rounded-xl border border-slate-200 dark:border-slate-800">
            {STATUS_FILTERS.map((f) => (
              <button
                key={f.key}
                type="button"
                onClick={() => setStatusFilter(f.key)}
                className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition ${
                  statusFilter === f.key
                    ? 'bg-civic-600 text-white shadow'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => fetchRequests(statusFilter)}
            className="p-2 rounded-xl border border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
            title="Refresh recovery requests"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {error && !selectedReq && (
        <div className="mb-4 p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 flex items-center gap-2 text-xs text-rose-700 dark:text-rose-300">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="py-10 text-center text-xs text-slate-500 dark:text-slate-400">
          Loading password recovery requests...
        </div>
      ) : requests.length === 0 ? (
        <div className="py-10 text-center text-xs text-slate-500 dark:text-slate-400 border border-dashed border-slate-300 dark:border-slate-800 rounded-2xl">
          No department password recovery requests found for this filter.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
              <tr>
                <th className="pb-3 font-semibold">Request ID</th>
                <th className="pb-3 font-semibold">Department</th>
                <th className="pb-3 font-semibold">Official Email</th>
                <th className="pb-3 font-semibold">Message</th>
                <th className="pb-3 font-semibold">Submitted</th>
                <th className="pb-3 font-semibold">Status</th>
                <th className="pb-3 font-semibold text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200/70 dark:divide-slate-800/60">
              {requests.map((r) => (
                <tr key={r.request_id} className="hover:bg-slate-50 dark:hover:bg-slate-900/40">
                  <td className="py-3 font-mono font-semibold text-slate-800 dark:text-slate-200">
                    {r.request_id}
                  </td>
                  <td className="py-3 font-semibold text-slate-900 dark:text-white">
                    {r.department_name}
                  </td>
                  <td className="py-3 text-slate-600 dark:text-slate-300">{r.department_email}</td>
                  <td className="py-3 max-w-xs truncate text-slate-600 dark:text-slate-300" title={r.request_message}>
                    {r.request_message}
                  </td>
                  <td className="py-3 text-slate-500 dark:text-slate-400 whitespace-nowrap">
                    {r.created_at ? new Date(r.created_at).toLocaleString() : 'N/A'}
                  </td>
                  <td className="py-3">
                    <RecoveryBadge status={r.status} />
                  </td>
                  <td className="py-3 text-right">
                    <button
                      type="button"
                      onClick={() => openDetailModal(r.request_id)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-civic-600/15 hover:bg-civic-600/25 text-civic-700 dark:text-civic-300 font-semibold transition"
                    >
                      <Eye className="w-3.5 h-3.5" /> Review
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Detail, Verification & Reset Modal */}
      {(selectedReq || detailLoading) && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/75 backdrop-blur-sm overflow-y-auto"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-2xl glass-panel rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-2xl relative my-8 max-h-[90vh] overflow-y-auto">
            <button
              type="button"
              onClick={() => {
                setSelectedReq(null);
                setError('');
                setActionMsg('');
              }}
              className="absolute top-5 right-5 p-1.5 rounded-lg text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white"
              aria-label="Close recovery detail modal"
            >
              <X className="w-5 h-5" />
            </button>

            {detailLoading && !selectedReq ? (
              <div className="py-16 text-center text-xs text-slate-500">Loading request details...</div>
            ) : (
              selectedReq && (
                <div className="space-y-5 text-xs">
                  <div className="flex flex-wrap items-center gap-3 pr-8">
                    <h4 className="text-lg font-bold text-slate-900 dark:text-white">
                      {selectedReq.request_id} &mdash; {selectedReq.department_name}
                    </h4>
                    <RecoveryBadge status={selectedReq.status} />
                  </div>

                  {error && (
                    <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/50 border border-rose-200 dark:border-rose-800 flex items-start gap-2 text-rose-700 dark:text-rose-300">
                      <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                      <span>{error}</span>
                    </div>
                  )}

                  {actionMsg && (
                    <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 flex items-start gap-2 text-emerald-700 dark:text-emerald-300">
                      <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
                      <span>{actionMsg}</span>
                    </div>
                  )}

                  {/* Core Details Grid */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-4 rounded-2xl bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800">
                    <div>
                      <span className="text-slate-500 dark:text-slate-400 block">Registered Email</span>
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {selectedReq.department_email}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 dark:text-slate-400 block">Submitted At</span>
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {selectedReq.created_at ? new Date(selectedReq.created_at).toLocaleString() : 'N/A'}
                      </span>
                    </div>
                    <div className="sm:col-span-2">
                      <span className="text-slate-500 dark:text-slate-400 block">Request Explanation</span>
                      <p className="mt-1 text-slate-800 dark:text-slate-200 whitespace-pre-wrap">
                        {selectedReq.request_message}
                      </p>
                    </div>
                    {selectedReq.rejection_reason && (
                      <div className="sm:col-span-2 p-2.5 rounded-xl bg-rose-50 dark:bg-rose-950/30 border border-rose-200 dark:border-rose-900/50 text-rose-700 dark:text-rose-300">
                        <strong>Rejection Reason:</strong> {selectedReq.rejection_reason}
                      </div>
                    )}
                  </div>

                  {/* Step 1: Pending Verification -> Issue Verification Code */}
                  {selectedReq.status === 'Pending Verification' && (
                    <div className="p-4 rounded-2xl bg-indigo-50 dark:bg-indigo-950/30 border border-indigo-200 dark:border-indigo-800/60 space-y-3">
                      <p className="font-semibold text-slate-900 dark:text-white">
                        Step 1: Begin Review &amp; Dispatch Verification Code
                      </p>
                      <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
                        This sends a one-time 8-character verification code strictly to{' '}
                        <strong>{selectedReq.department_email}</strong> and moves the request to Under Review.
                      </p>
                      <Button
                        type="button"
                        variant="primary"
                        loading={busyAction === 'review'}
                        onClick={handleStartReview}
                        className="inline-flex items-center gap-2"
                      >
                        <Send className="w-3.5 h-3.5" /> Send Verification Code &amp; Start Review
                      </Button>
                    </div>
                  )}

                  {/* Step 2: Under Review -> Two-factor Verification Form */}
                  {selectedReq.status === 'Under Review' && (
                    <form
                      onSubmit={handleVerify}
                      className="p-4 rounded-2xl bg-amber-50/70 dark:bg-amber-950/20 border border-amber-200 dark:border-amber-800/60 space-y-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <p className="font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                          <ShieldCheck className="w-4 h-4 text-amber-600 dark:text-amber-400" />
                          Step 2: Verify Registered Department Factors
                        </p>
                        <button
                          type="button"
                          onClick={handleStartReview}
                          disabled={busyAction === 'review'}
                          className="text-[11px] font-semibold text-civic-600 dark:text-civic-400 hover:underline"
                        >
                          Re-send Code
                        </button>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <div>
                          <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                            Confirm Official Email
                          </label>
                          <input
                            type="email"
                            required
                            value={verifiedEmail}
                            onChange={(e) => setVerifiedEmail(e.target.value)}
                            className="w-full bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 outline-none"
                          />
                        </div>
                        <div>
                          <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                            Department Username (e.g. dept_fire)
                          </label>
                          <input
                            type="text"
                            required
                            value={verifiedUsername}
                            onChange={(e) => setVerifiedUsername(e.target.value)}
                            placeholder="dept_..."
                            className="w-full bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 outline-none"
                          />
                        </div>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <div>
                          <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                            8-Character Verification Code
                          </label>
                          <input
                            type="text"
                            required
                            value={verificationCode}
                            onChange={(e) => setVerificationCode(e.target.value.toUpperCase())}
                            placeholder="Enter emailed code"
                            className="w-full bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 font-mono uppercase outline-none"
                          />
                        </div>
                        <div>
                          <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                            Verification Notes (Optional)
                          </label>
                          <input
                            type="text"
                            value={verificationNotes}
                            onChange={(e) => setVerificationNotes(e.target.value)}
                            placeholder="Phone/desk confirmation notes"
                            className="w-full bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 outline-none"
                          />
                        </div>
                      </div>

                      <Button
                        type="submit"
                        variant="primary"
                        loading={busyAction === 'verify'}
                        className="inline-flex items-center gap-2"
                      >
                        <ShieldCheck className="w-4 h-4" /> Verify Department Identity
                      </Button>
                    </form>
                  )}

                  {/* Step 3: Verified -> Reset Department Password */}
                  {selectedReq.status === 'Verified' && (
                    <div className="p-4 rounded-2xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/60 space-y-3">
                      <p className="font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                        <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                        Identity Verified &mdash; Ready to Reset Password
                      </p>
                      <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
                        Clicking <strong>Reset Department Password</strong> generates a temporary password on the
                        server, invalidates all active department sessions, enforces password change on first login, and
                        dispatches credentials strictly to <strong>{selectedReq.department_email}</strong>.
                      </p>
                      <Button
                        type="button"
                        variant="primary"
                        loading={busyAction === 'reset'}
                        onClick={handleResetPassword}
                        className="inline-flex items-center gap-2"
                      >
                        <KeyRound className="w-4 h-4" /> Reset Department Password
                      </Button>
                    </div>
                  )}

                  {/* Step 4: Completed -> Delivery Status & Retry if FAILED */}
                  {selectedReq.status === 'Password Reset Completed' && (
                    <div className="p-4 rounded-2xl bg-slate-100 dark:bg-slate-950/80 border border-slate-200 dark:border-slate-800 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                          <Clock className="w-4 h-4 text-civic-500" />
                          Temporary Password Dispatched
                        </span>
                        <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-200 dark:bg-slate-800 text-slate-800 dark:text-slate-200">
                          Email Status: {selectedReq.email_delivery_status || 'UNKNOWN'}
                        </span>
                      </div>
                      <p className="text-slate-600 dark:text-slate-300">
                        Password Reset At:{' '}
                        {selectedReq.password_reset_at
                          ? new Date(selectedReq.password_reset_at).toLocaleString()
                          : 'N/A'}
                        {' · '}
                        Department Permanent Change:{' '}
                        {selectedReq.password_changed_at ? (
                          <span className="text-emerald-600 dark:text-emerald-400 font-semibold">
                            Completed ({new Date(selectedReq.password_changed_at).toLocaleString()})
                          </span>
                        ) : (
                          <span className="text-amber-600 dark:text-amber-400 font-semibold">
                            Awaiting first login password change
                          </span>
                        )}
                      </p>

                      {selectedReq.email_delivery_status !== 'SENT' && !selectedReq.password_changed_at && (
                        <div className="pt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 dark:border-slate-800">
                          <span className="text-rose-600 dark:text-rose-400 flex items-center gap-1.5">
                            <MailWarning className="w-4 h-4" />
                            {selectedReq.email_delivery_error || 'Temporary password email failed to send.'}
                          </span>
                          <Button
                            type="button"
                            variant="danger"
                            loading={busyAction === 'retry'}
                            onClick={handleRetryEmail}
                          >
                            Retry Email Delivery
                          </Button>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Reject option for non-completed / non-rejected requests */}
                  {['Pending Verification', 'Under Review', 'Verified'].includes(selectedReq.status) && (
                    <div className="p-4 rounded-2xl bg-rose-50/70 dark:bg-rose-950/20 border border-rose-200 dark:border-rose-900/50 space-y-2.5">
                      <label className="block font-semibold text-rose-700 dark:text-rose-300">
                        Reject Suspicious or Unverified Request
                      </label>
                      <div className="flex flex-col sm:flex-row gap-2">
                        <input
                          type="text"
                          value={rejectionReason}
                          onChange={(e) => setRejectionReason(e.target.value)}
                          placeholder="Reason for rejecting recovery request (min 5 chars)..."
                          className="flex-1 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 px-3 py-2 rounded-xl border border-rose-300 dark:border-rose-800 outline-none"
                        />
                        <Button
                          type="button"
                          variant="danger"
                          loading={busyAction === 'reject'}
                          onClick={handleReject}
                          className="inline-flex items-center gap-1.5"
                        >
                          <XCircle className="w-4 h-4" /> Reject Request
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* Append-Only Audit Trail */}
                  {Array.isArray(selectedReq.audit_trail) && selectedReq.audit_trail.length > 0 && (
                    <div className="pt-2 border-t border-slate-200 dark:border-slate-800">
                      <h5 className="font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5 mb-2.5">
                        <History className="w-4 h-4 text-slate-500" /> Recovery Audit Trail
                      </h5>
                      <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                        {selectedReq.audit_trail.map((ev, idx) => (
                          <div
                            key={idx}
                            className="p-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px]"
                          >
                            <span className="font-mono font-semibold text-slate-800 dark:text-slate-200">
                              {ev.event}
                            </span>
                            <span className="text-slate-500 dark:text-slate-400">
                              {ev.timestamp ? new Date(ev.timestamp).toLocaleString() : ''}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )
            )}
          </div>
        </div>
      )}
    </div>
  );
};
