import React, { useState, useEffect } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import api, { openProtectedAttachment } from '../../services/api';
import { StatusBadge, SeverityBadge, PriorityBadge, UrgencyBadge, HandoverBadge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { AIAnalysisReport } from '../../components/complaints/AIAnalysisReport';
import { 
  Building2, MapPin, Calendar, Clock, UserCheck, Languages,
  ArrowLeft, CheckCircle2, AlertOctagon, Send, Image as ImageIcon, Trash2 
} from 'lucide-react';

export const AdminComplaintDetail = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [complaint, setComplaint] = useState(null);
  const [departments, setDepartments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [translating, setTranslating] = useState(false);

  // Department Assignment State (Primary, Shared, Sequential)
  const [assignMode, setAssignMode] = useState('PRIMARY_ONLY');
  const [selectedDeptId, setSelectedDeptId] = useState('');
  const [selectedSecDeptId, setSelectedSecDeptId] = useState('');
  const [reassignReason, setReassignReason] = useState('');
  const [assigning, setAssigning] = useState(false);

  // Sequential / Final Review Controls
  const [seqActionReason, setSeqActionReason] = useState('');
  const [seqActing, setSeqActing] = useState(false);
  const [finalReworkReason, setFinalReworkReason] = useState('');
  const [finalResNotes, setFinalResNotes] = useState('');
  const [finalActing, setFinalActing] = useState(false);

  // Quick Resolve State
  const [resolveModal, setResolveModal] = useState(false);
  const [resolutionNotes, setResolutionNotes] = useState('');
  const [resolving, setResolving] = useState(false);

  // Admin Status Control
  const [adminTargetStatus, setAdminTargetStatus] = useState('UNDER_REVIEW');
  const [adminStatusRemarks, setAdminStatusRemarks] = useState('');
  const [updatingAdminStatus, setUpdatingAdminStatus] = useState(false);

  const handleDelete = async () => {
    if (!window.confirm(`Are you sure you want to permanently delete complaint ${id}? This cannot be undone.`)) {
      return;
    }
    try {
      await api.delete(`/admin/complaints/${id}`);
      alert(`Complaint ${id} deleted successfully.`);
      navigate('/admin/complaints');
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to delete complaint.');
    }
  };

  const fetchData = async () => {
    setLoading(true);
    try {
      const [cmpRes, deptRes] = await Promise.all([
        api.get(`/admin/complaints/${id}`),
        api.get('/admin/departments')
      ]);
      setComplaint(cmpRes.data);
      setDepartments(deptRes.data || []);
      if (cmpRes.data.assigned_department_id) {
        setSelectedDeptId(cmpRes.data.assigned_department_id);
      }
      if (cmpRes.data.routing_strategy && ['PRIMARY_ONLY', 'SHARED', 'SEQUENTIAL'].includes(cmpRes.data.routing_strategy)) {
        setAssignMode(cmpRes.data.routing_strategy);
      }
      if (cmpRes.data.planned_secondary_department_id) {
        setSelectedSecDeptId(cmpRes.data.planned_secondary_department_id);
      }
      if (cmpRes.data.status) {
        setAdminTargetStatus(cmpRes.data.status);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [id]);

  const handleSaveDecision = async (decisionData) => {
    try {
      const res = await api.put(`/admin/complaints/${id}/decision`, decisionData);
      setComplaint(res.data);
      alert('Administrator review decision and classification successfully saved.');
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to save review decision.');
    }
  };

  const handleAssignDepartment = async (e) => {
    e.preventDefault();
    if (!selectedDeptId) return;
    if ((assignMode === 'SHARED' || assignMode === 'SEQUENTIAL') && (!selectedSecDeptId || selectedSecDeptId === selectedDeptId)) {
      alert('Please select a distinct secondary department for Shared or Sequential assignment.');
      return;
    }
    setAssigning(true);
    try {
      let res;
      if (assignMode === 'SHARED') {
        res = await api.post(`/admin/complaints/${id}/assign-shared`, {
          primary_department_id: selectedDeptId,
          secondary_department_id: selectedSecDeptId,
          reason: reassignReason,
        });
      } else if (assignMode === 'SEQUENTIAL') {
        res = await api.post(`/admin/complaints/${id}/assign-sequential`, {
          primary_department_id: selectedDeptId,
          secondary_department_id: selectedSecDeptId,
          reason: reassignReason,
        });
      } else {
        res = await api.put(`/admin/complaints/${id}/assign`, {
          department_id: selectedDeptId,
          reason: reassignReason,
        });
      }
      setComplaint(res.data);
      setReassignReason('');
      alert('Department routing updated successfully.');
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to assign department.');
    } finally {
      setAssigning(false);
    }
  };

  const handleSequentialDecision = async (action) => {
    setSeqActing(true);
    try {
      const res = await api.post(`/admin/complaints/${id}/sequential-decision`, {
        action,
        reason: seqActionReason,
        secondary_department_id: selectedSecDeptId || complaint?.planned_secondary_department_id,
      });
      setComplaint(res.data);
      setSeqActionReason('');
      alert(`Sequential decision (${action.replace(/_/g, ' ')}) applied.`);
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to process sequential decision.');
    } finally {
      setSeqActing(false);
    }
  };

  const handleFinalReview = async (approve) => {
    setFinalActing(true);
    try {
      const res = await api.post(`/admin/complaints/${id}/final-review`, {
        approve,
        resolution_description: finalResNotes,
        rework_reason: finalReworkReason,
      });
      setComplaint(res.data);
      setFinalReworkReason('');
      setFinalResNotes('');
      alert(approve ? 'Complaint approved & resolved!' : 'Returned to department(s) for additional work.');
    } catch (err) {
      alert(err.response?.data?.error || 'Final review action failed.');
    } finally {
      setFinalActing(false);
    }
  };

  const handleRerouteDecision = async (approve) => {
    try {
      const res = await api.post(`/admin/complaints/${id}/reroute-decision`, {
        approve,
        reason: reassignReason,
      });
      setComplaint(res.data);
      alert(approve ? 'Reroute request approved.' : 'Reroute request rejected.');
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to process reroute decision.');
    }
  };

  const handleAdminStatusUpdate = async (e) => {
    e.preventDefault();
    setUpdatingAdminStatus(true);
    try {
      const res = await api.put(`/admin/complaints/${id}/status`, {
        status: adminTargetStatus,
        remarks: adminStatusRemarks,
      });
      if (res.data?.complaint) {
        setComplaint(res.data.complaint);
      }
      setAdminStatusRemarks('');
      alert('Complaint status updated and creator notified.');
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to update status.');
    } finally {
      setUpdatingAdminStatus(false);
    }
  };

  const handleResolve = async (e) => {
    e.preventDefault();
    if (!resolutionNotes.trim()) return;
    setResolving(true);
    try {
      const res = await api.post(`/admin/complaints/${id}/resolve`, {
        resolution_description: resolutionNotes
      });
      setComplaint(res.data);
      setResolveModal(false);
      alert('Complaint marked as RESOLVED. Resolution email dispatched to citizen.');
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to resolve complaint.');
    } finally {
      setResolving(false);
    }
  };

  const handleTranslate = async () => {
    setTranslating(true);
    try {
      const res = await api.post(`/admin/complaints/${id}/translate`);
      setComplaint(res.data);
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to translate complaint.');
    } finally {
      setTranslating(false);
    }
  };

  if (loading) {
    return <div className="text-center py-20 text-slate-400 text-xs">Loading complaint intelligence...</div>;
  }

  if (!complaint) {
    return <div className="text-center py-20 text-rose-400 text-xs">Complaint not found.</div>;
  }

  const isCritical = complaint.severity === 'CRITICAL' || complaint.emergency_status;

  return (
    <div className="max-w-5xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <Link to="/admin/complaints" className="inline-flex items-center text-xs text-slate-400 hover:text-white space-x-1">
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Complaints Directory</span>
        </Link>

        <div className="flex items-center space-x-2">
          {isCritical && (
            <Link
              to={`/admin/emergency/${complaint.complaint_id}`}
              className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold animate-pulse shadow-lg shadow-rose-950/50"
            >
              <AlertOctagon className="w-4 h-4" />
              <span>Emergency Center</span>
            </Link>
          )}
          <button
            type="button"
            onClick={handleDelete}
            className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-rose-950/50 hover:bg-rose-900/60 border border-rose-800 text-rose-300 text-xs font-semibold transition"
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span>Delete Complaint</span>
          </button>
        </div>
      </div>

      {/* Top Header Card */}
      <div className="glass-panel p-6 rounded-3xl border border-slate-800 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-base font-bold text-civic-400">{complaint.complaint_id}</span>
            <StatusBadge status={complaint.status} />
            <SeverityBadge severity={complaint.severity} />
            <PriorityBadge priority={complaint.priority} />
            <UrgencyBadge urgency={complaint.urgency} />
            <HandoverBadge status={complaint.handover_status} />
          </div>

          <div className="flex items-center space-x-2">
            {complaint.status !== 'RESOLVED' && (
              <Button variant="success" size="sm" onClick={() => setResolveModal(true)}>
                <CheckCircle2 className="w-4 h-4 mr-1" />
                Resolve Complaint
              </Button>
            )}
          </div>
        </div>

        <div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-bold text-white">
              {complaint.translated_title_en || complaint.title}
            </h2>
            <div className="flex items-center space-x-2">
              <span className="text-[10px] font-mono uppercase px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                Lang: {(complaint.original_language || 'en').toUpperCase()}
              </span>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={translating}
                onClick={handleTranslate}
              >
                <Languages className="w-3.5 h-3.5 mr-1.5 text-civic-400" />
                <span>Translate to English</span>
              </Button>
            </div>
          </div>

          {complaint.translated_title_en && complaint.translated_title_en !== complaint.title && (
            <div className="text-xs text-slate-400 mt-1">
              Original Title: {complaint.title}
            </div>
          )}

          <div className="mt-3 p-4 rounded-xl bg-slate-950/60 border border-slate-800 text-xs text-slate-200 leading-relaxed space-y-2.5">
            <div>
              <span className="font-semibold text-civic-400">English Translation ({complaint.translation_source || 'DIRECT'}): </span>
              <span className="text-white">{complaint.translated_text_en || complaint.original_text}</span>
            </div>
            {(complaint.original_language !== 'en' || (complaint.translated_text_en && complaint.translated_text_en !== complaint.original_text)) && (
              <div className="pt-2 border-t border-slate-800 text-slate-400">
                <span className="font-semibold text-slate-400">Original Citizen Text ({(complaint.original_language || 'unknown').toUpperCase()}): </span>
                {complaint.original_text}
              </div>
            )}
          </div>
        </div>

        {/* Location & Metadata */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="bg-slate-900/60 p-3 rounded-xl border border-slate-800">
            <div className="flex items-center space-x-1.5 text-slate-400 mb-1">
              <MapPin className="w-3.5 h-3.5 text-rose-400" />
              <span>Location Address</span>
            </div>
            <div className="font-medium text-slate-200">{complaint.location?.address}</div>
            <div className="text-[10px] text-slate-500 font-mono mt-0.5">
              Coords: {complaint.location?.coordinates ? `${complaint.location.coordinates[1].toFixed(5)}, ${complaint.location.coordinates[0].toFixed(5)}` : 'N/A'}
            </div>
          </div>

          <div className="bg-slate-900/60 p-3 rounded-xl border border-slate-800">
            <div className="flex items-center space-x-1.5 text-slate-400 mb-1">
              <Building2 className="w-3.5 h-3.5 text-indigo-400" />
              <span>Assigned Department</span>
            </div>
            <div className="font-semibold text-white">{complaint.department || 'Awaiting Assignment'}</div>
            <div className="text-[10px] text-slate-500 mt-0.5">Assigned By: {complaint.assigned_by || 'None'}</div>
          </div>

          <div className="bg-slate-900/60 p-3 rounded-xl border border-slate-800">
            <div className="flex items-center space-x-1.5 text-slate-400 mb-1">
              <Calendar className="w-3.5 h-3.5 text-slate-400" />
              <span>Submission Time</span>
            </div>
            <div className="font-medium text-slate-200">{new Date(complaint.created_at).toLocaleString()}</div>
            <div className="text-[10px] text-slate-500 mt-0.5">Method: {complaint.input_method || 'TEXT'}</div>
          </div>
        </div>

        {/* Citizen Attachments */}
        {complaint.attachments && complaint.attachments.length > 0 && (
          <div>
            <div className="text-xs font-semibold text-slate-400 mb-2 flex items-center space-x-1.5">
              <ImageIcon className="w-3.5 h-3.5 text-civic-400" />
              <span>Citizen Evidence Attachments ({complaint.attachments.length})</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {complaint.attachments.map((att, idx) => (
                <button
                  type="button"
                  key={idx}
                  onClick={() => openProtectedAttachment(att)}
                  className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-xs text-civic-400 border border-slate-800 inline-flex items-center space-x-1 cursor-pointer"
                >
                  <span>Attachment #{idx + 1}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Resolution Summary & Evidence */}
        {(complaint.status === 'RESOLVED' || complaint.status === 'CLOSED') && (
          <div className="p-4 rounded-2xl border border-emerald-500/40 bg-emerald-950/20 space-y-2 text-xs">
            <div className="font-bold text-emerald-400 uppercase tracking-wider">Official Resolution</div>
            <p className="text-slate-200">{complaint.resolution_description || 'Resolved.'}</p>
            {complaint.resolution_evidence && complaint.resolution_evidence.length > 0 && (
              <div className="flex flex-wrap gap-2 pt-1">
                {complaint.resolution_evidence.map((ev, idx) => (
                  <button
                    type="button"
                    key={idx}
                    onClick={() => openProtectedAttachment(ev)}
                    className="px-2.5 py-1 rounded-lg bg-slate-900 text-emerald-300 border border-emerald-800/60 cursor-pointer"
                  >
                    Resolution Evidence #{idx + 1}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Embedded AI Analysis Report with Review/Override Controls */}
      <AIAnalysisReport
        complaint={complaint}
        onSaveDecision={handleSaveDecision}
        isAdmin={true}
        departments={departments}
      />

      {/* Department Assignment & Super Admin Assessment Section */}
      <div className="glass-panel p-5 rounded-2xl border border-slate-800 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-white flex items-center space-x-2">
            <Building2 className="w-4 h-4 text-indigo-400" />
            <span>Department Dispatch &amp; Super Admin Assessment</span>
          </h3>
          <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono">
            {complaint.auto_routed && (
              <span className="px-2 py-0.5 rounded bg-indigo-950/60 text-indigo-300 border border-indigo-800 font-bold">
                AI AUTO-ROUTED ({complaint.auto_routed_urgency_tier || 'URGENT'})
              </span>
            )}
            {complaint.predicted_department && (
              <span className="px-2 py-0.5 rounded bg-slate-900 text-slate-300 border border-slate-700">
                AI Predicted: {complaint.predicted_department}
              </span>
            )}
            {complaint.admin_assessment_status && (
              <span className="px-2 py-0.5 rounded bg-emerald-950/60 text-emerald-300 border border-emerald-800">
                Assessment: {complaint.admin_assessment_status.replace(/_/g, ' ')}
              </span>
            )}
          </div>
        </div>

        <form onSubmit={handleAssignDepartment} className="space-y-3 text-xs">
          <div className="flex flex-wrap gap-2">
            {[
              { key: 'PRIMARY_ONLY', label: 'Primary Department Only' },
              { key: 'SHARED', label: 'Assign to Both Departments (Shared Complaint)' },
              { key: 'SEQUENTIAL', label: 'Sequential Assignment (Stage 1 -> Stage 2)' },
            ].map((m) => (
              <button
                key={m.key}
                type="button"
                onClick={() => setAssignMode(m.key)}
                className={`px-3 py-1.5 rounded-xl font-semibold border transition ${
                  assignMode === m.key
                    ? 'bg-civic-600 text-white border-civic-500'
                    : 'bg-slate-950 text-slate-300 border-slate-800 hover:border-slate-700'
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
            <select
              value={selectedDeptId}
              onChange={(e) => setSelectedDeptId(e.target.value)}
              className="sm:col-span-4 bg-slate-950 text-slate-200 p-2.5 rounded-xl border border-slate-800 outline-none"
            >
              <option value="">-- Primary Department --</option>
              {departments.map((d) => (
                <option key={d.id || d._id} value={d.id || d._id}>
                  {d.department_name} ({d.department_email})
                </option>
              ))}
            </select>

            {assignMode !== 'PRIMARY_ONLY' && (
              <select
                value={selectedSecDeptId}
                onChange={(e) => setSelectedSecDeptId(e.target.value)}
                className="sm:col-span-4 bg-slate-950 text-slate-200 p-2.5 rounded-xl border border-slate-800 outline-none"
              >
                <option value="">-- Secondary Department --</option>
                {departments.map((d) => (
                  <option key={d.id || d._id} value={d.id || d._id}>
                    {d.department_name} ({d.department_email})
                  </option>
                ))}
              </select>
            )}

            <input
              type="text"
              value={reassignReason}
              onChange={(e) => setReassignReason(e.target.value)}
              placeholder={complaint.assigned_department_id ? 'Assignment / reassignment reason (audit trail)...' : 'Assignment note (optional)...'}
              className={`${assignMode === 'PRIMARY_ONLY' ? 'sm:col-span-5' : 'sm:col-span-4'} bg-slate-950 text-slate-200 p-2.5 rounded-xl border border-slate-800 outline-none`}
            />

            <Button type="submit" variant="primary" size="sm" loading={assigning} disabled={!selectedDeptId} className="sm:col-span-3">
              <Send className="w-3.5 h-3.5 mr-1.5" />
              {assignMode === 'SHARED'
                ? 'Assign Shared'
                : assignMode === 'SEQUENTIAL'
                ? 'Assign Sequential'
                : complaint.assigned_department_id
                ? (String(selectedDeptId) === String(complaint.assigned_department_id) ? 'Confirm Assessment' : 'Reassign Department')
                : 'Assign Department'}
            </Button>
          </div>
        </form>

        {/* Independent Departmental Tasks Board */}
        {Array.isArray(complaint.tasks) && complaint.tasks.length > 0 && (
          <div className="pt-3 border-t border-slate-800 space-y-2.5">
            <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              Independent Departmental Tasks ({complaint.tasks.length})
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              {complaint.tasks.map((t) => (
                <div key={t.task_id} className="p-3.5 rounded-2xl bg-slate-900/70 border border-slate-800 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-white">{t.department_name}</span>
                    <StatusBadge status={t.status} />
                  </div>
                  <div className="text-[11px] text-slate-400 font-mono">
                    {t.task_id} · Role: {t.task_role} · Strategy: {t.routing_strategy}
                  </div>
                  {t.overdue_escalated && (
                    <div className="text-[11px] font-bold text-rose-400">ACKNOWLEDGEMENT OVERDUE ESCALATED</div>
                  )}
                  {t.rejection_reason && (
                    <div className="text-[11px] text-rose-300">Rejection: {t.rejection_reason}</div>
                  )}
                  {t.completion_report?.work_summary && (
                    <div className="p-2 rounded-lg bg-emerald-950/30 border border-emerald-800/50 text-emerald-200 text-[11px]">
                      <strong>Completion Report:</strong> {t.completion_report.work_summary}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Workflow B: Sequential Primary Review Actions */}
        {complaint.routing_strategy === 'SEQUENTIAL' && complaint.sequential_stage === 'PRIMARY_COMPLETED_AWAITING_ADMIN' && (
          <div className="p-4 rounded-2xl bg-amber-950/30 border border-amber-700/60 space-y-3 text-xs">
            <div className="font-bold text-amber-300">
              Sequential Stage 1 Complete &mdash; Super Admin Review Required
            </div>
            <input
              type="text"
              value={seqActionReason}
              onChange={(e) => setSeqActionReason(e.target.value)}
              placeholder="Reason / instructions (required to complete without secondary or return for rework)..."
              className="w-full bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 outline-none"
            />
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="primary" size="sm" loading={seqActing} onClick={() => handleSequentialDecision('TRANSFER_TO_SECONDARY')}>
                Option 1: Transfer to Secondary Department
              </Button>
              <Button type="button" variant="success" size="sm" loading={seqActing} onClick={() => handleSequentialDecision('COMPLETE_WITHOUT_SECONDARY')}>
                Option 2: Complete Without Secondary
              </Button>
              <Button type="button" variant="danger" size="sm" loading={seqActing} onClick={() => handleSequentialDecision('RETURN_TO_PRIMARY')}>
                Option 3: Return for Primary Rework
              </Button>
            </div>
          </div>
        )}

        {/* Final Resolution Super Admin Approval Panel */}
        {complaint.status === 'AWAITING_SUPER_ADMIN_REVIEW' && complaint.sequential_stage !== 'PRIMARY_COMPLETED_AWAITING_ADMIN' && (
          <div className="p-4 rounded-2xl bg-emerald-950/30 border border-emerald-700/60 space-y-3 text-xs">
            <div className="font-bold text-emerald-300">
              All Required Departmental Work Submitted &mdash; Final Super Admin Resolution Review
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <input
                type="text"
                value={finalResNotes}
                onChange={(e) => setFinalResNotes(e.target.value)}
                placeholder="Final citizen resolution summary (optional)..."
                className="bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 outline-none"
              />
              <input
                type="text"
                value={finalReworkReason}
                onChange={(e) => setFinalReworkReason(e.target.value)}
                placeholder="Rework reason (only if returning to department)..."
                className="bg-slate-950 text-slate-100 p-2.5 rounded-xl border border-slate-800 outline-none"
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="success" size="sm" loading={finalActing} onClick={() => handleFinalReview(true)}>
                <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" /> Authorize Final Resolution
              </Button>
              <Button type="button" variant="danger" size="sm" loading={finalActing} onClick={() => handleFinalReview(false)}>
                Return for Additional Work
              </Button>
            </div>
          </div>
        )}

        {/* Low/Medium Pending Reroute Request Approval */}
        {complaint.reroute_request_status === 'PENDING_ADMIN_APPROVAL' && complaint.pending_reroute_request && (
          <div className="p-4 rounded-2xl bg-indigo-950/30 border border-indigo-700/60 space-y-2.5 text-xs">
            <div className="font-bold text-indigo-300">
              Pending Department Reroute Request ({complaint.pending_reroute_request.from_department_name} &rarr; {complaint.pending_reroute_request.suggested_department_name})
            </div>
            <div className="text-slate-300">Reason: {complaint.pending_reroute_request.reason}</div>
            <div className="flex gap-2">
              <Button type="button" variant="success" size="sm" onClick={() => handleRerouteDecision(true)}>
                Approve Transfer
              </Button>
              <Button type="button" variant="danger" size="sm" onClick={() => handleRerouteDecision(false)}>
                Reject &amp; Retain Current Dept
              </Button>
            </div>
          </div>
        )}

        {(complaint.assignment_history || []).length > 0 && (
          <div className="pt-3 border-t border-slate-800 space-y-2">
            <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              Routing &amp; Assignment Audit History ({complaint.assignment_history.length})
            </div>
            <div className="space-y-1.5">
              {complaint.assignment_history.map((ah, idx) => (
                <div key={idx} className="p-2.5 rounded-xl bg-slate-900/60 border border-slate-800 text-[11px] flex flex-wrap items-center justify-between gap-2">
                  <div className="space-y-0.5">
                    <div className="font-semibold text-slate-200">
                      <span className="font-mono text-civic-400 mr-1.5">{ah.assignment_type}</span>
                      {ah.previous_department ? `${ah.previous_department} → ` : ''}
                      {ah.assigned_department}
                    </div>
                    <div className="text-slate-400">
                      AI Predicted: {ah.original_predicted_department || 'N/A'} | Urgency: {ah.detected_urgency || 'N/A'}
                      {ah.reason ? ` | Reason: ${ah.reason}` : ''}
                    </div>
                  </div>
                  <span className="text-[10px] font-mono text-slate-500">
                    {ah.timestamp ? new Date(ah.timestamp).toLocaleString() : ''}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {(complaint.handover_status === 'Acknowledgement Overdue' || complaint.handover_status === 'Reassignment Required') && (
          <div className="p-3.5 rounded-2xl bg-rose-950/50 border border-rose-700 text-xs text-rose-200 space-y-1">
            <div className="font-bold uppercase tracking-wider text-rose-300">
              Super Admin Intervention Required: {complaint.handover_status}
            </div>
            <div>
              Original department ({complaint.department}) retains active responsibility until reassigned.
              {complaint.last_handover_rejection?.reason && ` Rejection Reason: ${complaint.last_handover_rejection.reason}`}
            </div>
          </div>
        )}

        {(complaint.handover_history || []).length > 0 && (
          <div className="pt-3 border-t border-slate-800 space-y-2">
            <div className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
              Critical Handover Audit Trail ({complaint.handover_history.length})
            </div>
            <div className="space-y-1.5">
              {complaint.handover_history.map((hh, idx) => (
                <div key={idx} className="p-2.5 rounded-xl bg-slate-900/60 border border-slate-800 text-[11px] space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-civic-400">{hh.event}</span>
                      <HandoverBadge status={hh.handover_status} />
                    </div>
                    <span className="text-[10px] font-mono text-slate-500">
                      {hh.timestamp ? new Date(hh.timestamp).toLocaleString() : ''}
                    </span>
                  </div>
                  <div className="text-slate-200">
                    {hh.original_department} &rarr; {hh.proposed_receiving_department}
                    {hh.reason ? ` | Reason: ${hh.reason}` : ''}
                  </div>
                  {(hh.rejection_reason || hh.super_admin_intervention || hh.acknowledged_by) && (
                    <div className="text-slate-400">
                      {hh.acknowledged_by && `Acknowledged By: ${hh.acknowledged_by} `}
                      {hh.rejection_reason && `Rejection: ${hh.rejection_reason} `}
                      {hh.super_admin_intervention && `Admin Intervention: ${hh.super_admin_intervention}`}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        <form onSubmit={handleAdminStatusUpdate} className="pt-3 border-t border-slate-800 grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
          <select
            value={adminTargetStatus}
            onChange={(e) => setAdminTargetStatus(e.target.value)}
            className="bg-slate-950 text-slate-200 p-2.5 rounded-xl border border-slate-800 outline-none"
          >
            <option value="SUBMITTED">Submitted</option>
            <option value="UNDER_REVIEW">Under Review</option>
            <option value="ASSIGNED">Assigned</option>
            <option value="ACCEPTED">Accepted</option>
            <option value="IN_PROGRESS">In Progress</option>
            <option value="ON_HOLD">On Hold</option>
            <option value="RESOLVED">Resolved</option>
            <option value="REJECTED">Rejected</option>
            <option value="REOPENED">Reopened</option>
            <option value="CLOSED">Closed</option>
          </select>
          <input
            type="text"
            value={adminStatusRemarks}
            onChange={(e) => setAdminStatusRemarks(e.target.value)}
            placeholder="Status remarks / rejection or reopen reason..."
            className="sm:col-span-2 bg-slate-950 text-slate-200 p-2.5 rounded-xl border border-slate-800 outline-none"
          />
          <Button type="submit" variant="secondary" size="sm" loading={updatingAdminStatus}>
            Update Status
          </Button>
        </form>
      </div>

      {/* Timeline */}
      <div className="glass-panel p-6 rounded-3xl border border-slate-800 space-y-4">
        <h3 className="text-sm font-bold text-white flex items-center space-x-2">
          <Clock className="w-4 h-4 text-civic-400" />
          <span>Complete Event & Audit Timeline</span>
        </h3>

        <div className="relative pl-6 space-y-5 before:absolute before:left-2 before:top-2 before:bottom-2 before:w-0.5 before:bg-slate-800">
          {(complaint.timeline || []).map((t, idx) => (
            <div key={idx} className="relative text-xs">
              <div className="absolute -left-6 top-0.5 w-3.5 h-3.5 rounded-full bg-civic-500 border-2 border-slate-900" />
              <div className="flex items-center space-x-2">
                <span className="font-semibold text-white uppercase">{t.event.replace('_', ' ')}</span>
                <span className="text-[10px] text-slate-500">{new Date(t.timestamp).toLocaleString()}</span>
                <span className="text-[10px] font-mono text-slate-400">Actor: {t.actor}</span>
              </div>
              {t.notes && <p className="text-slate-300 mt-1 text-[11px]">{t.notes}</p>}
            </div>
          ))}
        </div>
      </div>

      {/* Resolve Modal */}
      {resolveModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="max-w-md w-full glass-panel p-6 rounded-3xl border border-slate-800 shadow-2xl space-y-4 text-xs">
            <h3 className="text-base font-bold text-white flex items-center space-x-2">
              <CheckCircle2 className="w-5 h-5 text-emerald-400" />
              <span>Admin Resolution Override</span>
            </h3>

            <form onSubmit={handleResolve} className="space-y-3">
              <div>
                <label className="block text-slate-300 mb-1">Official Resolution Description</label>
                <textarea
                  rows={4}
                  required
                  value={resolutionNotes}
                  onChange={(e) => setResolutionNotes(e.target.value)}
                  placeholder="Remediation steps completed..."
                  className="w-full bg-slate-950 text-slate-100 p-3 rounded-xl border border-slate-800 outline-none"
                />
              </div>

              <div className="flex justify-end space-x-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setResolveModal(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="success" size="sm" loading={resolving}>
                  Confirm & Resolve
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
