import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { StatusBadge, SeverityBadge, UrgencyBadge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { GitMerge, ArrowRight, RefreshCw, Clock, Building2 } from 'lucide-react';

export const DepartmentSharedComplaints = () => {
  const { theme, palette } = useDepartmentTheme();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);

  const loadShared = async () => {
    setLoading(true);
    try {
      const res = await api.get('/department/shared-complaints');
      setItems(res.data?.items || []);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadShared();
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
            <GitMerge className="w-6 h-6" style={{ color: theme.accent }} />
            <span>Shared Complaints</span>
          </h2>
          <p className="text-xs mt-1" style={{ color: palette.textSecondary }}>
            Complaints co-assigned simultaneously to your department and a partner department. Manage your independent task below.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={loadShared}>
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
          Refresh
        </Button>
      </div>

      <div className="dept-panel rounded-2xl overflow-hidden">
        {loading ? (
          <div className="text-center py-16 text-xs" style={{ color: palette.textMuted }}>
            Loading shared complaints...
          </div>
        ) : items.length === 0 ? (
          <div className="text-center py-16 text-xs" style={{ color: palette.textMuted }}>
            No shared complaints assigned to your department at this time.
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
              const primaryDept = c.primary_department_name || c.ai_prediction?.primary_department || c.predicted_department || own.department_name;
              const secondaryDept = c.secondary_department_name || c.secondary_department || c.ai_prediction?.secondary_department || partner.department_name;
              return (
                <div
                  key={c.complaint_id}
                  className="p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 hover:opacity-95 transition"
                >
                  <div className="space-y-2 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold" style={{ color: theme.accent }}>
                        {c.complaint_id}
                      </span>
                      <StatusBadge status={c.status} />
                      <SeverityBadge severity={c.severity} />
                      <UrgencyBadge urgency={c.urgency} />
                      <span
                        className="text-[10px] font-mono font-bold px-2 py-0.5 rounded border"
                        style={{
                          backgroundColor: palette.badgeBg,
                          color: palette.badgeText,
                          borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
                        }}
                      >
                        {assignTypeLabel}
                      </span>
                      {c.original_language && (
                        <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded border" style={{ borderColor: palette.border, color: palette.textMuted }}>
                          Lang: {c.original_language.toUpperCase()}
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

                    {(c.translated_text_en || c.original_text) && (
                      <p className="text-xs line-clamp-2" style={{ color: palette.textSecondary }}>
                        {c.translated_text_en || c.original_text}
                      </p>
                    )}

                    <div className="flex flex-wrap items-center gap-3 text-xs">
                      <span className="inline-flex items-center gap-1" style={{ color: palette.textSecondary }}>
                        <Building2 className="w-3.5 h-3.5" style={{ color: theme.accent }} />
                        Primary: <strong style={{ color: palette.textPrimary }}>{primaryDept}</strong>
                        {secondaryDept && secondaryDept !== 'No Secondary Department' && (
                          <>
                            {' '}| Secondary: <strong style={{ color: palette.textPrimary }}>{secondaryDept}</strong>
                          </>
                        )}
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px]" style={{ color: palette.textMuted }}>
                        <Clock className="w-3.5 h-3.5" />
                        Submitted {c.created_at ? new Date(c.created_at).toLocaleString() : 'N/A'} | Updated {c.updated_at ? new Date(c.updated_at).toLocaleString() : 'N/A'}
                      </span>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1 text-xs">
                      <div
                        className="p-2.5 rounded-xl border"
                        style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
                      >
                        <div className="text-[10px] font-semibold uppercase" style={{ color: palette.textMuted }}>
                          Your Department Task ({own.department_name || theme.name})
                        </div>
                        <div className="mt-1">
                          <StatusBadge status={own.status || 'AWAITING_ACKNOWLEDGEMENT'} />
                        </div>
                      </div>
                      <div
                        className="p-2.5 rounded-xl border"
                        style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
                      >
                        <div className="text-[10px] font-semibold uppercase" style={{ color: palette.textMuted }}>
                          Partner Progress ({partner.department_name || 'Co-Responder'})
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2">
                          <StatusBadge status={partner.status || 'AWAITING_ACKNOWLEDGEMENT'} />
                          {partner.updated_at && (
                            <span className="text-[10px]" style={{ color: palette.textMuted }}>
                              Updated {new Date(partner.updated_at).toLocaleString()}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>

                  <Link to={`/department/complaints/${c.complaint_id}`} className="shrink-0">
                    <Button variant="department" size="sm">
                      <span>Manage My Task</span>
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

export default DepartmentSharedComplaints;
