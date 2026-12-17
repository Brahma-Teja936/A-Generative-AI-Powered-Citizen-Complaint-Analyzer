import React, { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import api from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { getDepartmentTheme } from '../../config/departmentThemes';
import { StatusBadge, SeverityBadge, PriorityBadge, UrgencyBadge } from '../../components/ui/Badge';
import { ArrowLeft, Building2, Clock, MapPin } from 'lucide-react';

export const DepartmentCrossComplaintDetail = () => {
  const { id } = useParams();
  const { palette, isLight } = useDepartmentTheme();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [accessDenied, setAccessDenied] = useState(false);

  useEffect(() => {
    const fetchOne = async () => {
      setLoading(true);
      setAccessDenied(false);
      try {
        const res = await api.get(`/department/all-complaints/${id}`);
        setData(res.data);
      } catch (err) {
        if (err?.response?.status === 403) {
          setAccessDenied(true);
        }
        console.error(err);
      } finally {
        setLoading(false);
      }
    };
    fetchOne();
  }, [id]);

  if (loading) {
    return (
      <div className="py-20 text-center text-xs" style={{ color: palette.textMuted }}>
        Loading complaint status details...
      </div>
    );
  }

  const c = data?.complaint;
  const progress = data?.progress_history || [];
  if (accessDenied) {
    return (
      <div className="py-20 text-center space-y-2 text-xs">
        <div className="text-rose-500 font-bold">Access Denied</div>
        <div style={{ color: palette.textMuted }}>
          This complaint is assigned to another department and is strictly restricted from your view.
        </div>
      </div>
    );
  }
  if (!c) {
    return <div className="py-20 text-center text-xs text-rose-500">Complaint record not found.</div>;
  }

  const dTheme = getDepartmentTheme(c.department);
  const statusHistory = c.status_history || [];

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      <div className="flex items-center justify-between">
        <Link
          to="/department/all-complaints"
          className="inline-flex items-center text-xs space-x-1 hover:opacity-80"
          style={{ color: palette.textSecondary }}
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to All Complaints</span>
        </Link>
        {c.can_manage && (
          <Link
            to={`/department/complaints/${c.complaint_id}`}
            className="text-xs font-semibold underline"
            style={{ color: dTheme.accent }}
          >
            Open in Assigned Queue &rarr;
          </Link>
        )}
      </div>

      <div className="dept-panel rounded-3xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-4" style={{ borderColor: palette.border }}>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-bold" style={{ color: dTheme.accent }}>
              {c.complaint_id}
            </span>
            <StatusBadge status={c.status} />
            <SeverityBadge severity={c.severity} />
            <PriorityBadge priority={c.priority} />
            <UrgencyBadge urgency={c.urgency} />
          </div>
          <span
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-semibold"
            style={{
              backgroundColor: isLight ? dTheme.light.badgeBg : dTheme.dark.badgeBg,
              color: isLight ? dTheme.light.badgeText : dTheme.dark.badgeText,
              borderColor: `rgba(${dTheme.primaryRgb}, 0.35)`,
            }}
          >
            <Building2 className="w-3.5 h-3.5" />
            <span>{c.department || 'Unassigned'}</span>
          </span>
        </div>

        <div>
          <h2 className="text-xl font-bold" style={{ color: palette.textPrimary }}>
            {c.translated_title_en || c.title}
          </h2>
          <p className="text-xs mt-2 leading-relaxed p-4 rounded-xl border" style={{ backgroundColor: palette.subtleBg, borderColor: palette.border, color: palette.textSecondary }}>
            {c.translated_text_en || c.original_text}
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div className="p-3 rounded-xl border flex items-start gap-2" style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}>
            <MapPin className="w-4 h-4 shrink-0 mt-0.5 text-rose-500" />
            <div>
              <div style={{ color: palette.textMuted }}>Location</div>
              <div className="font-medium" style={{ color: palette.textPrimary }}>
                {c.location?.address || c.location?.area || 'GPS Logged'}
              </div>
            </div>
          </div>
          <div className="p-3 rounded-xl border flex items-start gap-2" style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}>
            <Clock className="w-4 h-4 shrink-0 mt-0.5" style={{ color: dTheme.accent }} />
            <div>
              <div style={{ color: palette.textMuted }}>Category</div>
              <div className="font-medium" style={{ color: palette.textPrimary }}>
                {c.subcategory || c.category || 'General'}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Status & Progress History */}
      <div className="dept-panel rounded-3xl p-6 space-y-4">
        <h3 className="text-sm font-bold flex items-center gap-2" style={{ color: palette.textPrimary }}>
          <Clock className="w-4 h-4" style={{ color: dTheme.accent }} />
          <span>Complaint Status &amp; Work Progress Timeline</span>
        </h3>

        {statusHistory.length === 0 && progress.length === 0 ? (
          <div className="text-xs py-4" style={{ color: palette.textMuted }}>
            No status transitions logged yet.
          </div>
        ) : (
          <div className="space-y-3">
            {statusHistory.map((h, idx) => (
              <div key={idx} className="p-3.5 rounded-xl border text-xs space-y-1.5" style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {h.previous_status && <StatusBadge status={h.previous_status} />}
                    {h.previous_status && <span style={{ color: palette.textMuted }}>&rarr;</span>}
                    <StatusBadge status={h.new_status} />
                  </div>
                  <span className="text-[10px]" style={{ color: palette.textMuted }}>
                    {h.timestamp ? new Date(h.timestamp).toLocaleString() : ''}
                  </span>
                </div>
                {h.remarks && <p style={{ color: palette.textSecondary }}>{h.remarks}</p>}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
