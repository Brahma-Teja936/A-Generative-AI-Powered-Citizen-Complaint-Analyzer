import React, { useState, useEffect } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import api from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { StatusBadge, SeverityBadge, UrgencyBadge, HandoverBadge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { ArrowRight } from 'lucide-react';

export const DepartmentComplaints = () => {
  const [searchParams] = useSearchParams();
  const { theme, palette } = useDepartmentTheme();
  const [complaints, setComplaints] = useState([]);
  const [incomingHandovers, setIncomingHandovers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState(() => searchParams.get('status') || 'ALL');
  const [severity, setSeverity] = useState(() => searchParams.get('severity') || 'ALL');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);

  const fetchComplaints = async () => {
    setLoading(true);
    try {
      const res = await api.get(`/department/complaints?page=${page}&status=${status}&severity=${severity}`);
      setComplaints(res.data.items || []);
      setIncomingHandovers(res.data.incoming_handovers || []);
      setTotalPages(res.data.pages || 1);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchComplaints();
  }, [page, status, severity]);

  return (
    <div className="space-y-6">
      <div className="dept-header-banner rounded-3xl p-5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <span
            className="inline-block text-[10px] font-mono font-bold uppercase tracking-wider px-2 py-0.5 rounded border mb-1.5"
            style={{
              backgroundColor: palette.badgeBg,
              color: palette.badgeText,
              borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
            }}
          >
            {theme.name}
          </span>
          <h2 className="text-2xl font-extrabold" style={{ color: palette.textPrimary }}>
            Assigned Department Complaints
          </h2>
          <p className="text-xs mt-1" style={{ color: palette.textSecondary }}>
            Work orders assigned exclusively to your operations unit
          </p>
        </div>
      </div>

      {/* Incoming Critical Handover Requests */}
      {incomingHandovers.length > 0 && (
        <div className="dept-panel rounded-2xl p-4 sm:p-5 border-2 border-rose-500/60 bg-rose-500/5 space-y-3">
          <div className="text-sm font-extrabold text-rose-500">
            Incoming Critical Handover Requests ({incomingHandovers.length}) — Action Required
          </div>
          <div className="space-y-2">
            {incomingHandovers.map((ho) => (
              <div
                key={ho.complaint_id}
                className="p-4 rounded-xl border flex flex-col md:flex-row md:items-center justify-between gap-3"
                style={{ backgroundColor: palette.surfaceBg, borderColor: palette.border }}
              >
                <div className="space-y-1 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-bold" style={{ color: theme.accent }}>{ho.complaint_id}</span>
                    <UrgencyBadge urgency={ho.urgency || 'CRITICAL'} />
                    <HandoverBadge status={ho.handover_status} />
                  </div>
                  <div className="text-sm font-bold" style={{ color: palette.textPrimary }}>
                    {ho.translated_title_en || ho.title}
                  </div>
                  <p className="text-xs line-clamp-1" style={{ color: palette.textSecondary }}>
                    {ho.translated_text_en || ho.original_text}
                  </p>
                  <div className="text-[11px] flex flex-wrap gap-3" style={{ color: palette.textMuted }}>
                    <span>Original Dept: <b>{ho.pending_handover?.original_department_name || ho.department}</b></span>
                    <span>Location: {ho.location?.address || 'GPS Logged'}</span>
                    <span>Reason: {ho.pending_handover?.reason}</span>
                  </div>
                </div>
                <Link to={`/department/complaints/${ho.complaint_id}`} className="shrink-0">
                  <Button variant="emergency" size="sm">
                    Review &amp; Respond
                  </Button>
                </Link>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap gap-2 text-xs">
        {['ALL', 'ASSIGNED', 'ACCEPTED', 'IN_PROGRESS', 'ON_HOLD', 'RESOLVED'].map((st) => {
          const active = status === st;
          return (
            <button
              key={st}
              onClick={() => { setStatus(st); setPage(1); }}
              className="px-3 py-1.5 rounded-xl border transition font-semibold"
              style={
                active
                  ? {
                      backgroundColor: theme.primary,
                      color: theme.onPrimary,
                      borderColor: theme.primary,
                      boxShadow: `0 6px 16px -6px rgba(${theme.primaryRgb}, 0.55)`,
                    }
                  : {
                      backgroundColor: palette.surfaceBg,
                      color: palette.textSecondary,
                      borderColor: palette.border,
                    }
              }
            >
              {st.replace('_', ' ')}
            </button>
          );
        })}

        <select
          value={severity}
          onChange={(e) => { setSeverity(e.target.value); setPage(1); }}
          className="dept-input rounded-xl px-3 py-1.5 outline-none ml-auto"
        >
          <option value="ALL">All Severities</option>
          <option value="CRITICAL">Critical Only</option>
          <option value="HIGH">High</option>
          <option value="MEDIUM">Medium</option>
          <option value="LOW">Low</option>
        </select>
      </div>

      <div className="dept-panel rounded-2xl overflow-hidden">
        {loading ? (
          <div className="text-center py-16 text-xs" style={{ color: palette.textMuted }}>
            Loading assigned work orders...
          </div>
        ) : complaints.length === 0 ? (
          <div className="text-center py-16 text-xs" style={{ color: palette.textMuted }}>
            No complaints found matching filters.
          </div>
        ) : (
          <div className="divide-y" style={{ borderColor: palette.border }}>
            {complaints.map((c) => {
              const isUrgentAuto =
                c.auto_routed ||
                ['CRITICAL', 'IMMEDIATE', 'VERY HIGH'].includes((c.urgency || '').toUpperCase()) ||
                ['CRITICAL', 'VERY HIGH'].includes((c.priority || '').toUpperCase());
              return (
              <div
                key={c.complaint_id}
                className={`p-5 flex flex-col md:flex-row items-start md:items-center justify-between gap-4 transition ${
                  isUrgentAuto ? 'border-l-4' : ''
                }`}
                style={{
                  borderColor: palette.border,
                  borderLeftColor: isUrgentAuto ? theme.primary : undefined,
                }}
                onMouseEnter={(e) => { e.currentTarget.style.backgroundColor = palette.subtleBg; }}
                onMouseLeave={(e) => { e.currentTarget.style.backgroundColor = 'transparent'; }}
              >
                <div className="space-y-1.5 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-bold" style={{ color: theme.accent }}>
                      {c.complaint_id}
                    </span>
                    <StatusBadge status={c.status} />
                    <SeverityBadge severity={c.severity} />
                    <UrgencyBadge urgency={c.urgency} />
                    <HandoverBadge status={c.handover_status} />
                    {c.auto_routed && (
                      <span
                        className="text-[10px] font-mono font-bold uppercase px-2 py-0.5 rounded border"
                        style={{
                          backgroundColor: palette.badgeBg,
                          color: palette.badgeText,
                          borderColor: `rgba(${theme.primaryRgb}, 0.45)`,
                        }}
                      >
                        AI Auto-Routed
                      </span>
                    )}
                  </div>
                  <h3
                    className="text-base font-semibold flex items-center gap-2"
                    style={{ color: palette.textPrimary }}
                  >
                    <span>{c.translated_title_en || c.title}</span>
                    {c.original_language && c.original_language !== 'en' && (
                      <span
                        className="text-[9px] font-mono uppercase px-1.5 py-0.5 rounded border"
                        style={{
                          backgroundColor: palette.badgeBg,
                          color: palette.badgeText,
                          borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
                        }}
                      >
                        {c.original_language}→EN
                      </span>
                    )}
                  </h3>
                  <p className="text-xs line-clamp-2 max-w-3xl" style={{ color: palette.textSecondary }}>
                    {c.translated_text_en || c.original_text}
                  </p>
                  <div className="text-[11px] flex flex-wrap gap-4 pt-1" style={{ color: palette.textMuted }}>
                    <span>AI Predicted Dept: {c.predicted_department || c.ai_prediction?.primary_department || c.department}</span>
                    <span>Subcategory: {c.subcategory}</span>
                    <span>Location: {c.location?.address || 'GPS Logged'}</span>
                    <span>Submitted: {c.created_at ? new Date(c.created_at).toLocaleString() : 'Recent'}</span>
                  </div>
                </div>

                <Link to={`/department/complaints/${c.complaint_id}`}>
                  <Button variant="department" size="sm" className="whitespace-nowrap">
                    <span>Manage Order</span>
                    <ArrowRight className="w-3.5 h-3.5 ml-1.5" />
                  </Button>
                </Link>
              </div>
              );
            })}
          </div>
        )}
      </div>

      {totalPages > 1 && (
        <div className="flex justify-center space-x-2 text-xs">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          <span className="px-3 py-2 font-mono" style={{ color: palette.textMuted }}>
            Page {page} of {totalPages}
          </span>
          <Button variant="secondary" size="sm" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
            Next
          </Button>
        </div>
      )}
    </div>
  );
};
