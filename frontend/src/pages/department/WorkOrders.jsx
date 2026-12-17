import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { StatusBadge, SeverityBadge, UrgencyBadge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Wrench, Play, ArrowRight, RefreshCw, Clock } from 'lucide-react';

export const DepartmentWorkOrders = () => {
  const { theme, palette } = useDepartmentTheme();
  const [orders, setOrders] = useState([]);
  const [summary, setSummary] = useState({});
  const [statusFilter, setStatusFilter] = useState('ACTIVE');
  const [loading, setLoading] = useState(true);
  const [acceptingId, setAcceptingId] = useState(null);

  const fetchWorkOrders = async () => {
    setLoading(true);
    try {
      const res = await api.get(`/department/work-orders?status=${statusFilter}`);
      setOrders(res.data?.items || []);
      setSummary(res.data?.summary || {});
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchWorkOrders();
  }, [statusFilter]);

  const handleQuickAccept = async (complaintId) => {
    setAcceptingId(complaintId);
    try {
      await api.post(`/department/complaints/${complaintId}/accept`);
      await fetchWorkOrders();
    } catch (err) {
      alert(err.response?.data?.error || 'Could not accept work order');
    } finally {
      setAcceptingId(null);
    }
  };

  const tabs = [
    { key: 'ACTIVE', label: `Active Dispatch (${(summary.assigned || 0) + (summary.accepted || 0) + (summary.in_progress || 0) + (summary.on_hold || 0)})` },
    { key: 'ASSIGNED', label: `Pending Accept (${summary.assigned || 0})` },
    { key: 'ACCEPTED', label: `Accepted (${summary.accepted || 0})` },
    { key: 'IN_PROGRESS', label: `In Progress (${summary.in_progress || 0})` },
    { key: 'ON_HOLD', label: `On Hold (${summary.on_hold || 0})` },
    { key: 'RESOLVED', label: `Completed (${summary.resolved || 0})` },
    { key: 'ALL', label: `All (${summary.total || 0})` },
  ];

  return (
    <div className="space-y-5">
      <div className="dept-header-banner rounded-2xl p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <span
            className="inline-block text-[10px] font-mono font-bold uppercase px-2 py-0.5 rounded border mb-1"
            style={{
              backgroundColor: palette.badgeBg,
              color: palette.badgeText,
              borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
            }}
          >
            {theme.name}
          </span>
          <h2 className="text-xl sm:text-2xl font-extrabold flex items-center gap-2" style={{ color: palette.textPrimary }}>
            <Wrench className="w-5 h-5" style={{ color: theme.accent }} />
            <span>Department Work Orders</span>
          </h2>
          <p className="text-xs mt-1" style={{ color: palette.textSecondary }}>
            Dispatch field units, accept assigned cases, monitor crew progress logs, and track resolution milestones
          </p>
        </div>

        <Button type="button" variant="secondary" size="sm" onClick={fetchWorkOrders}>
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
          <span>Refresh Orders</span>
        </Button>
      </div>

      {/* Stage Filter Tabs */}
      <div className="flex flex-wrap gap-2 text-xs">
        {tabs.map((tab) => {
          const active = statusFilter === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setStatusFilter(tab.key)}
              className="px-3 py-1.5 rounded-xl border font-semibold transition"
              style={
                active
                  ? {
                      backgroundColor: theme.primary,
                      color: theme.onPrimary,
                      borderColor: theme.primary,
                    }
                  : {
                      backgroundColor: palette.surfaceBg,
                      color: palette.textSecondary,
                      borderColor: palette.border,
                    }
              }
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Work Order Cards */}
      <div className="space-y-3">
        {loading ? (
          <div className="dept-panel rounded-2xl p-12 text-center text-xs" style={{ color: palette.textMuted }}>
            Loading department work orders...
          </div>
        ) : orders.length === 0 ? (
          <div className="dept-panel rounded-2xl p-12 text-center text-xs" style={{ color: palette.textMuted }}>
            No work orders in this stage for {theme.name}.
          </div>
        ) : (
          orders.map((wo) => (
            <div
              key={wo.complaint_id}
              className="dept-panel rounded-2xl p-4 sm:p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4"
            >
              <div className="space-y-1.5 min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-bold" style={{ color: theme.accent }}>
                    {wo.complaint_id}
                  </span>
                  <StatusBadge status={wo.status} />
                  <SeverityBadge severity={wo.severity} />
                  <UrgencyBadge urgency={wo.urgency} />
                </div>

                <h3 className="text-sm sm:text-base font-bold" style={{ color: palette.textPrimary }}>
                  {wo.translated_title_en || wo.title}
                </h3>

                <p className="text-xs line-clamp-2" style={{ color: palette.textSecondary }}>
                  {wo.translated_text_en || wo.original_text}
                </p>

                <div className="flex flex-wrap items-center gap-4 text-[11px] pt-1" style={{ color: palette.textMuted }}>
                  <span>Area: {wo.location?.address || wo.location?.area || 'GPS Logged'}</span>
                  {wo.estimated_completion && (
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3 h-3" />
                      <span>Target: {wo.estimated_completion}</span>
                    </span>
                  )}
                </div>

                {wo.latest_progress && (
                  <div
                    className="mt-2 p-2.5 rounded-xl border text-[11px]"
                    style={{ backgroundColor: palette.subtleBg, borderColor: palette.border, color: palette.textSecondary }}
                  >
                    <span className="font-semibold" style={{ color: theme.accent }}>
                      Latest Update:{' '}
                    </span>
                    {wo.latest_progress.description}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {wo.status === 'ASSIGNED' && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    loading={acceptingId === wo.complaint_id}
                    onClick={() => handleQuickAccept(wo.complaint_id)}
                  >
                    <Play className="w-3.5 h-3.5 mr-1" />
                    <span>Accept Order</span>
                  </Button>
                )}
                <Link to={`/department/complaints/${wo.complaint_id}`}>
                  <Button variant="department" size="sm">
                    <span>Update &amp; Evidence</span>
                    <ArrowRight className="w-3.5 h-3.5 ml-1" />
                  </Button>
                </Link>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
