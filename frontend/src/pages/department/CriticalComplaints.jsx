import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { StatusBadge, SeverityBadge, UrgencyBadge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { AlertOctagon, ArrowRight, RefreshCw, MapPin } from 'lucide-react';

export const DepartmentCriticalComplaints = () => {
  const { theme, palette } = useDepartmentTheme();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);

  const loadCritical = async () => {
    setLoading(true);
    try {
      const res = await api.get('/department/critical-complaints');
      setItems(res.data?.items || []);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCritical();
  }, []);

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
          <h2 className="text-2xl font-extrabold flex items-center gap-2" style={{ color: palette.textPrimary }}>
            <AlertOctagon className="w-6 h-6 text-rose-500" />
            <span>Critical &amp; High Urgency Complaints</span>
          </h2>
          <p className="text-xs mt-1" style={{ color: palette.textSecondary }}>
            Assigned or shared incidents flagged Critical, Very High, or High urgency (Low &amp; Medium excluded)
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={loadCritical}>
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
          Refresh
        </Button>
      </div>

      <div className="dept-panel rounded-2xl overflow-hidden">
        {loading ? (
          <div className="text-center py-16 text-xs" style={{ color: palette.textMuted }}>
            Scanning critical &amp; high-urgency queue...
          </div>
        ) : items.length === 0 ? (
          <div className="text-center py-16 text-xs" style={{ color: palette.textMuted }}>
            No Critical, Very High, or High urgency complaints assigned or shared with your department.
          </div>
        ) : (
          <div className="divide-y" style={{ borderColor: palette.border }}>
            {items.map((c) => {
              const own = c.own_task || {};
              const partner = (c.other_department_tasks || [])[0] || {};
              const assignTypeLabel =
                c.assignment_type_label ||
                (c.routing_mode === 'AI_AUTOMATIC_SHARED' || c.assignment_strategy === 'AUTOMATIC_SHARED'
                  ? 'Automatic Shared'
                  : 'Super Admin Shared');
              return (
              <div
                key={c.complaint_id}
                className="p-5 flex flex-col md:flex-row md:items-center justify-between gap-4 hover:bg-rose-500/5 transition"
              >
                <div className="space-y-1.5 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-bold text-rose-500">{c.complaint_id}</span>
                    <UrgencyBadge urgency={c.urgency} />
                    <SeverityBadge severity={c.severity} />
                    <StatusBadge status={c.status} />
                    {c.routing_strategy === 'SHARED' && (
                      <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-400 border border-indigo-500/30">
                        {assignTypeLabel.toUpperCase()}
                      </span>
                    )}
                    {c.routing_strategy === 'SEQUENTIAL' && (
                      <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-amber-500/15 text-amber-400 border border-amber-500/30">
                        SEQUENTIAL
                      </span>
                    )}
                    {c.original_language && (
                      <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded border" style={{ borderColor: palette.border, color: palette.textMuted }}>
                        {c.original_language.toUpperCase()}
                      </span>
                    )}
                    {c.category && (
                      <span className="text-[10px] px-2 py-0.5 rounded border" style={{ borderColor: palette.border, color: palette.textSecondary }}>
                        {c.category}
                      </span>
                    )}
                  </div>
                  <h3 className="text-base font-bold" style={{ color: palette.textPrimary }}>
                    {c.translated_title_en || c.title}
                  </h3>
                  <p className="text-xs line-clamp-2" style={{ color: palette.textSecondary }}>
                    {c.translated_text_en || c.original_text}
                  </p>
                  {c.routing_strategy === 'SHARED' && (
                    <div className="text-[11px] flex flex-wrap items-center gap-3" style={{ color: palette.textSecondary }}>
                      <span>Own Task: <b>{own.status || 'AWAITING_ACKNOWLEDGEMENT'}</b></span>
                      {partner.department_name && (
                        <span>Partner ({partner.department_name}): <b>{partner.status || 'AWAITING_ACKNOWLEDGEMENT'}</b></span>
                      )}
                    </div>
                  )}
                  <div className="text-[11px] flex flex-wrap gap-4" style={{ color: palette.textMuted }}>
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="w-3 h-3" /> {c.location?.address || 'GPS Logged'}
                    </span>
                    <span>Submitted: {c.created_at ? new Date(c.created_at).toLocaleString() : 'N/A'}</span>
                    <span>Updated: {c.updated_at ? new Date(c.updated_at).toLocaleString() : 'N/A'}</span>
                  </div>
                </div>

                <Link to={`/department/complaints/${c.complaint_id}`} className="shrink-0">
                  <Button variant="emergency" size="sm">
                    <span>Respond</span>
                    <ArrowRight className="w-3.5 h-3.5 ml-1.5" />
                  </Button>
                </Link>
              </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};

export default DepartmentCriticalComplaints;
