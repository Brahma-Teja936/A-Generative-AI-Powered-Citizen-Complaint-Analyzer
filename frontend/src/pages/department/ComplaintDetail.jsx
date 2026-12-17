import React, { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import api, { openProtectedAttachment } from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { StatusBadge, SeverityBadge, UrgencyBadge, HandoverBadge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { 
  CheckCircle2, Play, Clock, ArrowLeft, Image as ImageIcon, AlertTriangle, ArrowRightLeft
} from 'lucide-react';

export const DepartmentComplaintDetail = () => {
  const { id } = useParams();
  const { theme, palette } = useDepartmentTheme();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  // Forms
  const [progressDesc, setProgressDesc] = useState('');
  const [progressStatus, setProgressStatus] = useState('IN_PROGRESS');
  const [estCompletion, setEstCompletion] = useState('');
  const [progressFiles, setProgressFiles] = useState([]);
  const [updatingProgress, setUpdatingProgress] = useState(false);

  // Unified Status Transition Form
  const [targetStatus, setTargetStatus] = useState('IN_PROGRESS');
  const [statusRemarks, setStatusRemarks] = useState('');
  const [updatingStatus, setUpdatingStatus] = useState(false);

  // Resolution Form
  const [showResolveModal, setShowResolveModal] = useState(false);
  const [resolutionDesc, setResolutionDesc] = useState('');
  const [resolutionFiles, setResolutionFiles] = useState([]);
  const [resolving, setResolving] = useState(false);

  // Critical Handover States
  const [rerouteTargetId, setRerouteTargetId] = useState('');
  const [rerouteReason, setRerouteReason] = useState('');
  const [rerouting, setRerouting] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [handoverActing, setHandoverActing] = useState(false);

  // Departmental Task Acknowledgement, Rejection & Completion Report States
  const [taskActing, setTaskActing] = useState(false);
  const [taskRejectOpen, setTaskRejectOpen] = useState(false);
  const [taskRejectReason, setTaskRejectReason] = useState('');
  const [taskUnable, setTaskUnable] = useState(false);
  const [showCompletionModal, setShowCompletionModal] = useState(false);
  const [compSummary, setCompSummary] = useState('');
  const [compRemarks, setCompRemarks] = useState('');
  const [compFiles, setCompFiles] = useState([]);
  const [submittingComp, setSubmittingComp] = useState(false);

  const fetchDetail = async () => {
    setLoading(true);
    try {
      const res = await api.get(`/department/complaints/${id}`);
      setData(res.data);
      if (res.data?.complaint?.status) {
        setTargetStatus(res.data.complaint.status);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDetail();
  }, [id]);

  const handleAccept = async () => {
    try {
      await api.post(`/department/complaints/${id}/accept`);
      fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to accept complaint');
    }
  };

  const handleStatusUpdate = async (e) => {
    e.preventDefault();
    setUpdatingStatus(true);
    try {
      await api.put(`/department/complaints/${id}/status`, {
        status: targetStatus,
        remarks: statusRemarks,
      });
      setStatusRemarks('');
      fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to update status');
    } finally {
      setUpdatingStatus(false);
    }
  };

  const handleAddProgress = async (e) => {
    e.preventDefault();
    if (!progressDesc.trim()) return;
    setUpdatingProgress(true);

    try {
      const formData = new FormData();
      formData.append('description', progressDesc);
      formData.append('status', progressStatus);
      if (estCompletion) formData.append('estimated_completion', estCompletion);
      progressFiles.forEach((file) => formData.append('evidence', file));

      await api.post(`/department/complaints/${id}/progress`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });

      setProgressDesc('');
      setProgressFiles([]);
      fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to log progress');
    } finally {
      setUpdatingProgress(false);
    }
  };

  const handleResolve = async (e) => {
    e.preventDefault();
    if (!resolutionDesc.trim()) return;
    setResolving(true);

    try {
      const formData = new FormData();
      formData.append('resolution_description', resolutionDesc);
      resolutionFiles.forEach((file) => formData.append('evidence', file));

      await api.post(`/department/complaints/${id}/resolve`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });

      setShowResolveModal(false);
      fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to resolve complaint');
    } finally {
      setResolving(false);
    }
  };

  const handleInitiateReroute = async (e) => {
    e.preventDefault();
    if (!rerouteTargetId || !rerouteReason.trim()) return;
    setRerouting(true);
    try {
      await api.post(`/department/complaints/${id}/reroute`, {
        target_department_id: rerouteTargetId,
        reason: rerouteReason,
      });
      setRerouteTargetId('');
      setRerouteReason('');
      await fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to initiate re-routing');
    } finally {
      setRerouting(false);
    }
  };

  const handleAcknowledgeHandover = async () => {
    setHandoverActing(true);
    try {
      await api.post(`/department/complaints/${id}/handover/acknowledge`);
      await fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to acknowledge handover');
    } finally {
      setHandoverActing(false);
    }
  };

  const handleRejectHandover = async (e) => {
    e.preventDefault();
    if (!rejectReason.trim()) return;
    setHandoverActing(true);
    try {
      await api.post(`/department/complaints/${id}/handover/reject`, { reason: rejectReason });
      setRejectReason('');
      setShowRejectBox(false);
      await fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to submit rejection');
    } finally {
      setHandoverActing(false);
    }
  };

  const handleAcknowledgeTask = async () => {
    setTaskActing(true);
    try {
      await api.post(`/department/complaints/${id}/tasks/acknowledge`);
      await fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to acknowledge task');
    } finally {
      setTaskActing(false);
    }
  };

  const handleRejectTask = async (e) => {
    e.preventDefault();
    if (!taskRejectReason.trim()) return;
    setTaskActing(true);
    try {
      await api.post(`/department/complaints/${id}/tasks/reject`, {
        reason: taskRejectReason,
        unable: taskUnable,
      });
      setTaskRejectReason('');
      setTaskRejectOpen(false);
      await fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to submit rejection');
    } finally {
      setTaskActing(false);
    }
  };

  const handleCompleteTaskReport = async (e) => {
    e.preventDefault();
    if (!compSummary.trim()) return;
    setSubmittingComp(true);
    try {
      const formData = new FormData();
      formData.append('work_summary', compSummary);
      formData.append('remarks', compRemarks);
      compFiles.forEach((f) => formData.append('evidence', f));
      await api.post(`/department/complaints/${id}/tasks/complete`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setShowCompletionModal(false);
      setCompSummary('');
      setCompRemarks('');
      setCompFiles([]);
      await fetchDetail();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to submit completion report');
    } finally {
      setSubmittingComp(false);
    }
  };

  if (loading) {
    return (
      <div className="text-center py-20 text-xs" style={{ color: palette.textMuted }}>
        Loading work order...
      </div>
    );
  }

  const c = data?.complaint;
  const history = data?.progress_history || [];
  const rerouteTargets = data?.reroute_targets || [];

  if (!c) {
    return <div className="text-center py-20 text-rose-500 text-xs">Work order not found.</div>;
  }

  const isResolved = c.status === 'RESOLVED' || c.status === 'CLOSED';
  const isRejected = c.status === 'REJECTED';
  const isReceivingPending = c.handover_viewer_role === 'RECEIVING_PENDING';
  const isCritical =
    c.auto_routed_urgency_tier === 'CRITICAL' ||
    ['CRITICAL', 'IMMEDIATE'].includes((c.urgency || '').toUpperCase()) ||
    (c.severity || '').toUpperCase() === 'CRITICAL' ||
    (c.priority || '').toUpperCase() === 'CRITICAL';
  const hasActiveHandover = ['Transfer Pending Acknowledgement', 'Acknowledgement Overdue'].includes(c.handover_status);
  const handoverHistory = c.handover_history || [];
  const tasks = c.tasks || [];
  const ownTask = tasks.find((t) => t.is_own_task) || null;
  const otherTasks = tasks.filter((t) => !t.is_own_task);
  const needsExplicitAck = ownTask && ['AWAITING_ACKNOWLEDGEMENT', 'ASSIGNED'].includes(ownTask.status) && !isReceivingPending;
  const isSharedOrSequential = ['SHARED', 'SEQUENTIAL'].includes((c.routing_strategy || '').toUpperCase());

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <Link
          to="/department/complaints"
          className="inline-flex items-center text-xs space-x-1 transition-opacity hover:opacity-80"
          style={{ color: palette.textSecondary }}
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Assigned Orders</span>
        </Link>
        <span className="font-mono text-xs font-semibold" style={{ color: theme.accent }}>
          Order #{c.complaint_id}
        </span>
      </div>

      {/* Main Order Card */}
      <div className="dept-panel p-6 rounded-3xl space-y-4">
        <div
          className="flex flex-wrap items-center justify-between gap-3 border-b pb-4"
          style={{ borderColor: palette.border }}
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-bold" style={{ color: theme.accent }}>
              {c.complaint_id}
            </span>
            <StatusBadge status={c.status} />
            <SeverityBadge severity={c.severity} />
            <UrgencyBadge urgency={c.urgency} />
            <HandoverBadge status={c.handover_status} />
          </div>

          {!isReceivingPending && (
            <div className="flex flex-wrap items-center gap-2">
              {c.status === 'ASSIGNED' && !needsExplicitAck && (
                <Button variant="department" size="sm" onClick={handleAccept}>
                  <Play className="w-3.5 h-3.5 mr-1" />
                  Accept Work Order
                </Button>
              )}
              {!isResolved && ownTask?.status !== 'COMPLETED' && (
                <Button variant="department" size="sm" onClick={() => setShowCompletionModal(true)}>
                  <CheckCircle2 className="w-3.5 h-3.5 mr-1" />
                  {c.routing_strategy === 'SEQUENTIAL' && ownTask?.task_role !== 'SECONDARY'
                    ? 'Complete Primary Department Work & Notify Super Admin'
                    : 'Submit Completion Report'}
                </Button>
              )}
              {!isResolved && !isSharedOrSequential && (
                <Button variant="success" size="sm" onClick={() => setShowResolveModal(true)}>
                  <CheckCircle2 className="w-3.5 h-3.5 mr-1" />
                  Mark Resolved
                </Button>
              )}
            </div>
          )}
        </div>

        <div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-bold" style={{ color: palette.textPrimary }}>
              {c.translated_title_en || c.title}
            </h2>
            {c.original_language && (
              <span
                className="text-[10px] font-mono uppercase px-2 py-0.5 rounded border"
                style={{
                  backgroundColor: palette.badgeBg,
                  color: palette.badgeText,
                  borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
                }}
              >
                Lang: {c.original_language.toUpperCase()}
              </span>
            )}
          </div>
          {c.translated_title_en && c.translated_title_en !== c.title && (
            <div className="text-xs mt-1" style={{ color: palette.textMuted }}>
              Original Title: {c.title}
            </div>
          )}
          <div
            className="mt-3 p-4 rounded-xl border text-xs leading-relaxed space-y-2.5"
            style={{
              backgroundColor: palette.subtleBg,
              borderColor: palette.border,
              color: palette.textSecondary,
            }}
          >
            <div>
              <span className="font-semibold" style={{ color: theme.accent }}>
                English Translation ({c.translation_source || 'DIRECT'}):{' '}
              </span>
              <span style={{ color: palette.textPrimary }}>{c.translated_text_en || c.original_text}</span>
            </div>
            {(c.original_language !== 'en' || (c.translated_text_en && c.translated_text_en !== c.original_text)) && (
              <div className="pt-2 border-t" style={{ borderColor: palette.border, color: palette.textMuted }}>
                <span className="font-semibold">
                  Original Citizen Text ({(c.original_language || 'unknown').toUpperCase()}):{' '}
                </span>
                {c.original_text}
              </div>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div
            className="p-3.5 rounded-xl border"
            style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
          >
            <div style={{ color: palette.textMuted }}>Category &amp; Assignment</div>
            <div className="font-semibold mt-0.5" style={{ color: palette.textPrimary }}>
              {c.category || c.ai_prediction?.complaint_category || 'General Civic'}
            </div>
            <div className="text-[11px] mt-0.5" style={{ color: theme.accent }}>
              {c.assignment_type_label || (c.routing_mode === 'AI_AUTOMATIC_SHARED' ? 'Automatic Shared' : c.routing_strategy || 'Primary Only')}
            </div>
          </div>
          <div
            className="p-3.5 rounded-xl border"
            style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
          >
            <div style={{ color: palette.textMuted }}>Primary &amp; Secondary Dept</div>
            <div className="font-semibold mt-0.5" style={{ color: palette.textPrimary }}>
              {c.ai_prediction?.primary_department || c.predicted_department || c.department}
            </div>
            {c.secondary_department && c.secondary_department !== 'No Secondary Department' && (
              <div className="text-[11px] mt-0.5" style={{ color: palette.textSecondary }}>
                Secondary: {c.secondary_department}
              </div>
            )}
          </div>
          <div
            className="p-3.5 rounded-xl border"
            style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
          >
            <div style={{ color: palette.textMuted }}>Location Address</div>
            <div className="font-medium mt-0.5" style={{ color: palette.textPrimary }}>
              {c.location?.address || 'GPS Coordinates Logged'}
            </div>
          </div>
          <div
            className="p-3.5 rounded-xl border"
            style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
          >
            <div style={{ color: palette.textMuted }}>Submitted / Last Update</div>
            <div className="font-medium mt-0.5" style={{ color: palette.textPrimary }}>
              {c.created_at ? new Date(c.created_at).toLocaleString() : 'N/A'}
            </div>
            <div className="text-[11px] mt-0.5" style={{ color: palette.textMuted }}>
              Updated: {c.updated_at ? new Date(c.updated_at).toLocaleString() : 'N/A'}
            </div>
          </div>
        </div>

        {/* Citizen Attachments */}
        {c.attachments && c.attachments.length > 0 && (
          <div>
            <div
              className="text-xs font-semibold mb-2 flex items-center space-x-1.5"
              style={{ color: palette.textMuted }}
            >
              <ImageIcon className="w-3.5 h-3.5" style={{ color: theme.accent }} />
              <span>Citizen Evidence Attachments ({c.attachments.length})</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {c.attachments.map((att, idx) => (
                <button
                  type="button"
                  key={idx}
                  onClick={() => openProtectedAttachment(att)}
                  className="px-3 py-1.5 rounded-lg text-xs border inline-flex items-center space-x-1 transition-opacity hover:opacity-80 cursor-pointer"
                  style={{
                    backgroundColor: palette.badgeBg,
                    color: palette.badgeText,
                    borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
                  }}
                >
                  <span>Attachment #{idx + 1}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Official Resolution Evidence */}
        {isResolved && (
          <div className="p-4 rounded-2xl border border-emerald-500/40 bg-emerald-500/10 space-y-2 text-xs">
            <div className="font-bold text-emerald-500 uppercase tracking-wider">Resolution Summary</div>
            <p style={{ color: palette.textPrimary }}>{c.resolution_description || 'Work completed.'}</p>
            {c.resolution_evidence && c.resolution_evidence.length > 0 && (
              <div className="flex flex-wrap gap-2 pt-1">
                {c.resolution_evidence.map((ev, idx) => (
                  <button
                    type="button"
                    key={idx}
                    onClick={() => openProtectedAttachment(ev)}
                    className="px-2.5 py-1 rounded-lg border border-emerald-500/40 text-emerald-500 cursor-pointer"
                    style={{ backgroundColor: palette.surfaceBg }}
                  >
                    Resolution Evidence #{idx + 1}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Explicit Departmental Task Acknowledgement / Reject Panel */}
      {needsExplicitAck && (
        <div className="dept-panel p-5 rounded-3xl border-2 border-amber-500/60 bg-amber-500/5 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-extrabold" style={{ color: palette.textPrimary }}>
                Explicit Assignment Acknowledgement Required ({ownTask.task_id})
              </h3>
              <p className="mt-0.5" style={{ color: palette.textSecondary }}>
                Opening this complaint does not count as acknowledgement.
                {ownTask.deadline_at ? ` Acknowledge deadline: ${new Date(ownTask.deadline_at).toLocaleString()}` : ''}
              </p>
            </div>
            <StatusBadge status={ownTask.status} />
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="success" size="sm" loading={taskActing} onClick={handleAcknowledgeTask}>
              <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />
              Acknowledge Assignment
            </Button>
            <Button type="button" variant="danger" size="sm" onClick={() => setTaskRejectOpen((v) => !v)}>
              Reject / Unable to Complete
            </Button>
          </div>
          {taskRejectOpen && (
            <form onSubmit={handleRejectTask} className="space-y-2.5 pt-2 border-t" style={{ borderColor: palette.border }}>
              <label className="flex items-center gap-2 text-xs" style={{ color: palette.textSecondary }}>
                <input type="checkbox" checked={taskUnable} onChange={(e) => setTaskUnable(e.target.checked)} />
                <span>Mark as Unable to Complete (resource/scope constraint)</span>
              </label>
              <textarea
                rows={2}
                required
                minLength={5}
                value={taskRejectReason}
                onChange={(e) => setTaskRejectReason(e.target.value)}
                placeholder="Provide clear reason for rejection or inability to complete (alerting Super Admin)..."
                className="dept-input w-full p-2.5 rounded-xl outline-none"
              />
              <Button type="submit" variant="danger" size="sm" loading={taskActing}>
                Confirm &amp; Alert Super Admin
              </Button>
            </form>
          )}
        </div>
      )}

      {/* Independent Task & Shared Coordination Panel */}
      {tasks.length > 0 && (
        <div className="dept-panel p-5 rounded-3xl space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold" style={{ color: palette.textPrimary }}>
              Departmental Task Status ({c.routing_strategy || 'PRIMARY_ONLY'})
            </h3>
            {ownTask && <StatusBadge status={ownTask.status} />}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {ownTask && (
              <div className="p-3.5 rounded-xl border" style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}>
                <div className="text-[10px] font-bold uppercase" style={{ color: palette.textMuted }}>
                  Your Independent Task ({ownTask.task_role})
                </div>
                <div className="font-bold mt-1" style={{ color: palette.textPrimary }}>{ownTask.department_name}</div>
                <div className="mt-1.5 flex items-center gap-2">
                  <StatusBadge status={ownTask.status} />
                  <span className="font-mono text-[10px]" style={{ color: palette.textMuted }}>v{ownTask.version || 1}</span>
                </div>
              </div>
            )}
            {otherTasks.map((ot) => (
              <div key={ot.task_id} className="p-3.5 rounded-xl border" style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}>
                <div className="text-[10px] font-bold uppercase" style={{ color: palette.textMuted }}>
                  Partner Department High-Level Status (Read-Only)
                </div>
                <div className="font-bold mt-1" style={{ color: palette.textPrimary }}>{ot.department_name}</div>
                <div className="mt-1.5 flex items-center gap-2">
                  <StatusBadge status={ot.status} />
                  {ot.updated_at && (
                    <span className="text-[10px]" style={{ color: palette.textMuted }}>
                      Updated {new Date(ot.updated_at).toLocaleString()}
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Receiving Department Explicit Handover Acknowledgement Panel */}
      {isReceivingPending && c.pending_handover && (
        <div className="dept-panel p-6 rounded-3xl border-2 border-rose-500/70 bg-rose-500/5 space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-base font-extrabold text-rose-500 flex items-center gap-2">
              <AlertTriangle className="w-5 h-5 animate-pulse" />
              <span>Incoming Critical Handover — Explicit Acknowledgement Required</span>
            </h3>
            <HandoverBadge status={c.handover_status} />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="p-3 rounded-xl border" style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}>
              <div style={{ color: palette.textMuted }}>Original Department (Currently Retaining Responsibility)</div>
              <div className="font-bold mt-0.5" style={{ color: palette.textPrimary }}>
                {c.pending_handover.original_department_name}
              </div>
            </div>
            <div className="p-3 rounded-xl border" style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}>
              <div style={{ color: palette.textMuted }}>Re-routing Timestamp / Deadline</div>
              <div className="font-mono mt-0.5" style={{ color: palette.textPrimary }}>
                {c.pending_handover.initiated_at ? new Date(c.pending_handover.initiated_at).toLocaleString() : 'Now'}
                {c.pending_handover.deadline_at ? ` (Due: ${new Date(c.pending_handover.deadline_at).toLocaleTimeString()})` : ''}
              </div>
            </div>
          </div>

          <div className="p-3 rounded-xl border" style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}>
            <div className="font-semibold" style={{ color: palette.textMuted }}>Re-routing Reason:</div>
            <p className="mt-1" style={{ color: palette.textPrimary }}>{c.pending_handover.reason}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="success"
              size="sm"
              loading={handoverActing}
              onClick={handleAcknowledgeHandover}
            >
              <CheckCircle2 className="w-4 h-4 mr-1.5" />
              <span>Acknowledge &amp; Accept Responsibility</span>
            </Button>
            <Button
              type="button"
              variant="danger"
              size="sm"
              onClick={() => setShowRejectBox(!showRejectBox)}
            >
              <span>Unable to Accept</span>
            </Button>
          </div>

          {showRejectBox && (
            <form onSubmit={handleRejectHandover} className="space-y-2 pt-2 border-t" style={{ borderColor: palette.border }}>
              <label className="block font-semibold" style={{ color: palette.textSecondary }}>
                Reason Unable to Accept (Notifies Super Admin &amp; Original Department)
              </label>
              <textarea
                rows={2}
                required
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="Explain why your department cannot accept this Critical complaint..."
                className="dept-input w-full p-2.5 rounded-xl outline-none"
              />
              <Button type="submit" variant="danger" size="sm" loading={handoverActing}>
                Submit Rejection &amp; Alert Super Admin
              </Button>
            </form>
          )}
        </div>
      )}

      {/* Original Department Responsibility Retention Warning */}
      {!isReceivingPending && ['Transfer Pending Acknowledgement', 'Acknowledgement Overdue', 'Reassignment Required'].includes(c.handover_status) && (
        <div className="dept-panel p-5 rounded-2xl border-2 border-amber-500/60 bg-amber-500/10 text-xs space-y-1.5">
          <div className="font-extrabold flex items-center gap-2 text-amber-500">
            <AlertTriangle className="w-4 h-4" />
            <span>
              {c.handover_status === 'Acknowledgement Overdue'
                ? 'ACKNOWLEDGEMENT OVERDUE — Your Department Retains Active Emergency Responsibility'
                : c.handover_status === 'Reassignment Required'
                ? 'Receiving Department Unable to Accept — Your Department Retains Responsibility (Super Admin Alerted)'
                : 'Transfer Pending Acknowledgement — Your Department Retains Active Responsibility'}
            </span>
          </div>
          <p style={{ color: palette.textSecondary }}>
            {c.pending_handover
              ? `Awaiting explicit acknowledgement from ${c.pending_handover.receiving_department_name}. Continue emergency coordination until responsibility transfer completes.`
              : `Proposed receiving department rejected transfer (${c.last_handover_rejection?.reason || 'No reason'}). Super Admin reassessment requested.`}
          </p>
        </div>
      )}

      {/* Urgency-Aware Wrong-Department Re-routing */}
      {!isReceivingPending && !isResolved && !isRejected && !hasActiveHandover && rerouteTargets.length > 0 && c.routing_strategy !== 'SHARED' && (
        <div className="dept-panel p-6 rounded-3xl space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold flex items-center gap-2" style={{ color: palette.textPrimary }}>
              <ArrowRightLeft className="w-4 h-4" style={{ color: theme.accent }} />
              <span>
                {isCritical
                  ? 'Re-route Critical Complaint (Safe Responsibility Handover)'
                  : 'Request / Initiate Wrong-Department Re-routing'}
              </span>
            </h3>
            <span className="text-[11px]" style={{ color: palette.textMuted }}>
              {isCritical
                ? 'Original department retains responsibility until receiving department explicitly acknowledges'
                : 'High/Very High reroutes directly; Low/Medium requests Super Admin approval'}
            </span>
          </div>

          <form onSubmit={handleInitiateReroute} className="grid grid-cols-1 sm:grid-cols-12 gap-3">
            <select
              required
              value={rerouteTargetId}
              onChange={(e) => setRerouteTargetId(e.target.value)}
              className="sm:col-span-4 dept-input p-2.5 rounded-xl outline-none"
            >
              <option value="">-- Select Correct Department --</option>
              {rerouteTargets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.department_name}
                </option>
              ))}
            </select>
            <input
              type="text"
              required
              value={rerouteReason}
              onChange={(e) => setRerouteReason(e.target.value)}
              placeholder="Re-routing reason (e.g. Live 11kV transformer fire requires Electricity & Power crew)..."
              className="sm:col-span-5 dept-input p-2.5 rounded-xl outline-none"
            />
            <Button type="submit" variant="danger" size="sm" loading={rerouting} className="sm:col-span-3">
              Initiate Handover
            </Button>
          </form>
        </div>
      )}

      {/* Status Management Panel (Only active when this department is currently responsible) */}
      {!isReceivingPending && (
      <div className="dept-panel p-6 rounded-3xl space-y-4 text-xs">
        <h3 className="text-sm font-bold" style={{ color: palette.textPrimary }}>
          Update Complaint Status &amp; Remarks
        </h3>
        <form onSubmit={handleStatusUpdate} className="space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                Complaint Status
              </label>
              <select
                value={targetStatus}
                onChange={(e) => setTargetStatus(e.target.value)}
                className="dept-input w-full p-2.5 rounded-xl outline-none"
              >
                <option value="ACCEPTED">Accepted</option>
                <option value="IN_PROGRESS">In Progress</option>
                <option value="ON_HOLD">On Hold</option>
                {!isSharedOrSequential && <option value="RESOLVED">Resolved</option>}
                <option value="REJECTED">Rejected</option>
                <option value="REOPENED">Reopened</option>
                {!isSharedOrSequential && <option value="CLOSED">Closed</option>}
              </select>
            </div>
            <div className="sm:col-span-2">
              <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                Officer Remarks (Required for On Hold / Rejected)
              </label>
              <input
                type="text"
                value={statusRemarks}
                onChange={(e) => setStatusRemarks(e.target.value)}
                placeholder="Explain status transition or field progress for the citizen..."
                className="dept-input w-full p-2.5 rounded-xl outline-none"
              />
            </div>
          </div>
          <Button type="submit" variant="department" size="sm" loading={updatingStatus}>
            Save Status Update &amp; Notify Creator
          </Button>
        </form>
      </div>
      )}

      {/* Add Progress Update Form */}
      {!isResolved && !isReceivingPending && (
        <div className="dept-panel p-6 rounded-3xl space-y-4 text-xs">
          <h3 className="text-sm font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
            <Clock className="w-4 h-4" style={{ color: theme.accent }} />
            <span>Add Work Progress & Evidence</span>
          </h3>

          <form onSubmit={handleAddProgress} className="space-y-4">
            <div>
              <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                Progress Description / Crew Action
              </label>
              <textarea
                rows={3}
                required
                value={progressDesc}
                onChange={(e) => setProgressDesc(e.target.value)}
                placeholder="e.g. Repair vehicle dispatched. Damaged asphalt removed and base layer ready..."
                className="dept-input w-full p-3 rounded-xl outline-none text-xs"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                  Update Status
                </label>
                <select
                  value={progressStatus}
                  onChange={(e) => setProgressStatus(e.target.value)}
                  className="dept-input w-full p-2.5 rounded-xl outline-none"
                >
                  <option value="IN_PROGRESS">IN PROGRESS</option>
                  <option value="ON_HOLD">ON HOLD</option>
                </select>
              </div>

              <div>
                <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                  Estimated Completion Date
                </label>
                <input
                  type="date"
                  value={estCompletion}
                  onChange={(e) => setEstCompletion(e.target.value)}
                  className="dept-input w-full p-2 rounded-xl outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                Upload Work Evidence Photo/Doc
              </label>
              <input
                type="file"
                multiple
                accept="image/*,.pdf"
                onChange={(e) => e.target.files && setProgressFiles(Array.from(e.target.files))}
                className="text-xs file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border file:cursor-pointer"
                style={{ color: palette.textMuted }}
              />
            </div>

            <Button type="submit" variant="department" size="sm" loading={updatingProgress}>
              Post Progress Update
            </Button>
          </form>
        </div>
      )}

      {/* Critical Handover Audit Trail */}
      {handoverHistory.length > 0 && (
        <div className="dept-panel p-6 rounded-3xl space-y-4">
          <h3 className="text-sm font-bold flex items-center gap-2" style={{ color: palette.textPrimary }}>
            <ArrowRightLeft className="w-4 h-4" style={{ color: theme.accent }} />
            <span>Critical Handover Audit Trail ({handoverHistory.length})</span>
          </h3>
          <div className="space-y-2.5">
            {handoverHistory.map((hh, idx) => (
              <div
                key={idx}
                className="p-3.5 rounded-xl border text-xs space-y-1"
                style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold" style={{ color: theme.accent }}>{hh.event}</span>
                    <HandoverBadge status={hh.handover_status} />
                  </div>
                  <span className="text-[10px]" style={{ color: palette.textMuted }}>
                    {hh.timestamp ? new Date(hh.timestamp).toLocaleString() : ''}
                  </span>
                </div>
                <div style={{ color: palette.textPrimary }}>
                  {hh.original_department} &rarr; {hh.proposed_receiving_department}
                </div>
                {hh.reason && <div style={{ color: palette.textSecondary }}>Re-route Reason: {hh.reason}</div>}
                {hh.rejection_reason && <div className="text-rose-500">Rejection Reason: {hh.rejection_reason}</div>}
                {hh.super_admin_intervention && (
                  <div style={{ color: palette.textSecondary }}>Intervention: {hh.super_admin_intervention}</div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Progress History List */}
      <div className="dept-panel p-6 rounded-3xl space-y-4">
        <h3 className="text-sm font-bold" style={{ color: palette.textPrimary }}>
          Work Log & Updates ({history.length})
        </h3>
        {history.length === 0 ? (
          <div className="text-xs py-4" style={{ color: palette.textMuted }}>
            No progress logs recorded yet.
          </div>
        ) : (
          <div className="space-y-3">
            {history.map((h, idx) => (
              <div
                key={idx}
                className="p-4 rounded-xl border text-xs space-y-2"
                style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold" style={{ color: theme.accent }}>
                    {h.status}
                  </span>
                  <span className="text-[10px]" style={{ color: palette.textMuted }}>
                    {new Date(h.created_at).toLocaleString()}
                  </span>
                </div>
                <p style={{ color: palette.textSecondary }}>{h.description}</p>
                {h.evidence && h.evidence.length > 0 && (
                  <div className="flex gap-2 pt-1">
                    {h.evidence.map((ev, i) => (
                      <button
                        type="button"
                        key={i}
                        onClick={() => openProtectedAttachment(ev)}
                        className="text-[11px] underline cursor-pointer"
                        style={{ color: theme.accent }}
                      >
                        Evidence #{i + 1}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Submit Completion Report Modal (Shared / Sequential / Review-First Workflows) */}
      {showCompletionModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="max-w-md w-full dept-panel p-6 rounded-3xl shadow-2xl space-y-4 text-xs">
            <h3 className="text-base font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
              <CheckCircle2 className="w-5 h-5 text-emerald-500" />
              <span>
                {c.routing_strategy === 'SEQUENTIAL' && ownTask?.task_role !== 'SECONDARY'
                  ? 'Complete Primary Department Work & Notify Super Admin'
                  : 'Submit Departmental Completion Report'}
              </span>
            </h3>
            <p style={{ color: palette.textSecondary }}>
              {c.routing_strategy === 'SHARED'
                ? 'This completes ONLY your department task. Overall resolution requires all participating departments and final Super Admin verification.'
                : 'Your report moves the complaint to Awaiting Super Admin Review.'}
            </p>
            <form onSubmit={handleCompleteTaskReport} className="space-y-3">
              <div>
                <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                  Work Summary (Required)
                </label>
                <textarea
                  rows={3}
                  required
                  minLength={5}
                  value={compSummary}
                  onChange={(e) => setCompSummary(e.target.value)}
                  placeholder="Describe completed operations, field repairs, or containment actions..."
                  className="dept-input w-full p-3 rounded-xl outline-none"
                />
              </div>
              <div>
                <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                  Additional Remarks (Optional)
                </label>
                <input
                  type="text"
                  value={compRemarks}
                  onChange={(e) => setCompRemarks(e.target.value)}
                  placeholder="Any handover or inspection notes for Super Admin..."
                  className="dept-input w-full p-2.5 rounded-xl outline-none"
                />
              </div>
              <div>
                <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                  Upload Completion Evidence
                </label>
                <input
                  type="file"
                  multiple
                  accept="image/*,.pdf"
                  onChange={(e) => e.target.files && setCompFiles(Array.from(e.target.files))}
                  className="text-xs file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border file:cursor-pointer"
                  style={{ color: palette.textMuted }}
                />
              </div>
              <div className="flex justify-end space-x-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setShowCompletionModal(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="success" size="sm" loading={submittingComp}>
                  Submit Report &amp; Notify Super Admin
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Resolve Modal */}
      {showResolveModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="max-w-md w-full dept-panel p-6 rounded-3xl shadow-2xl space-y-4 text-xs">
            <h3 className="text-base font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
              <CheckCircle2 className="w-5 h-5 text-emerald-500" />
              <span>Resolve Complaint Work Order</span>
            </h3>

            <p style={{ color: palette.textSecondary }}>
              Please document the final remediation steps. This will notify the citizen and dispatch an official resolution email.
            </p>

            <form onSubmit={handleResolve} className="space-y-3">
              <div>
                <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                  Resolution Description (Required)
                </label>
                <textarea
                  rows={4}
                  required
                  value={resolutionDesc}
                  onChange={(e) => setResolutionDesc(e.target.value)}
                  placeholder="Detailed summary of repairs completed, parts replaced, or site cleared..."
                  className="dept-input w-full p-3 rounded-xl outline-none"
                />
              </div>

              <div>
                <label className="block font-medium mb-1" style={{ color: palette.textSecondary }}>
                  Resolution Evidence Photos
                </label>
                <input
                  type="file"
                  multiple
                  accept="image/*,.pdf"
                  onChange={(e) => e.target.files && setResolutionFiles(Array.from(e.target.files))}
                  className="text-xs file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border file:cursor-pointer"
                  style={{ color: palette.textMuted }}
                />
              </div>

              <div className="flex justify-end space-x-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setShowResolveModal(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="success" size="sm" loading={resolving}>
                  Confirm & Finalize Resolution
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
