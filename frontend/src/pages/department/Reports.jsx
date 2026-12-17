import React, { useState, useEffect, useMemo } from 'react';
import api from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { getDepartmentDashboardConfig } from '../../config/departmentDashboards';
import { Button } from '../../components/ui/Button';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  BarChart,
  Bar,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import { BarChart3, Download, Calendar, CheckCircle2, Clock, AlertTriangle } from 'lucide-react';

export const DepartmentReports = () => {
  const { theme, palette, isLight } = useDepartmentTheme();
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const config = useMemo(() => getDepartmentDashboardConfig(theme.name), [theme.name]);

  useEffect(() => {
    const fetchAnalytics = async () => {
      setLoading(true);
      try {
        const res = await api.get(`/department/analytics?days=${days}`);
        setData(res.data);
      } catch (err) {
        console.error(err);
      } finally {
        setLoading(false);
      }
    };
    fetchAnalytics();
  }, [days]);

  const stats = data?.stats || {};
  const charts = data?.charts || {};

  const downloadReportCsv = () => {
    const rows = [
      ['Department', theme.name],
      ['Window (Days)', String(days)],
      ['Total Assigned', String(stats.total || 0)],
      ['Open Workload', String(stats.total_workload || 0)],
      ['Resolved', String(stats.resolved || 0)],
      ['Resolution Rate (%)', String(stats.resolution_rate_pct || 0)],
      ['Average Resolution Time (Hours)', stats.avg_resolution_hours != null ? String(stats.avg_resolution_hours) : 'N/A'],
      ['Critical Open', String(stats.critical || 0)],
      [],
      ['Date', 'Incoming Complaints', 'Resolved'],
      ...(charts.daily_trend || []).map((d) => [d.date, String(d.complaints), String(d.resolved)]),
    ];
    const csv = rows.map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${theme.id}-analytics-${days}d.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const tooltipStyle = {
    backgroundColor: isLight ? '#FFFFFF' : '#0F172A',
    borderColor: palette.border,
    borderRadius: '12px',
    color: palette.textPrimary,
    fontSize: '12px',
    boxShadow: isLight ? '0 10px 25px -5px rgba(15, 23, 42, 0.12)' : '0 10px 25px -5px rgba(0, 0, 0, 0.55)',
  };
  const tooltipItemStyle = { color: palette.textPrimary };
  const tooltipLabelStyle = { color: palette.textPrimary, fontWeight: 700 };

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
            <BarChart3 className="w-5 h-5" style={{ color: theme.accent }} />
            <span>Reports &amp; Operational Analytics</span>
          </h2>
          <p className="text-xs mt-1" style={{ color: palette.textSecondary }}>
            Real-time service metrics, resolution speed, ward/area breakdown, and exportable compliance reports
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl border overflow-hidden" style={{ borderColor: palette.border }}>
            {[7, 14, 30].map((d) => (
              <button
                key={d}
                type="button"
                onClick={() => setDays(d)}
                className="px-3 py-1.5 text-xs font-semibold transition"
                style={
                  days === d
                    ? { backgroundColor: theme.primary, color: theme.onPrimary }
                    : { backgroundColor: palette.surfaceBg, color: palette.textSecondary }
                }
              >
                {d}D
              </button>
            ))}
          </div>

          <Button type="button" variant="department" size="sm" onClick={downloadReportCsv} disabled={loading}>
            <Download className="w-3.5 h-3.5 mr-1.5" />
            <span>Export CSV Report</span>
          </Button>
        </div>
      </div>

      {loading ? (
        <div className="dept-panel rounded-2xl p-16 text-center text-xs" style={{ color: palette.textMuted }}>
          Generating live operational analytics report...
        </div>
      ) : (
        <>
          {/* Summary Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="dept-card p-4 rounded-2xl">
              <div className="text-[11px] uppercase font-semibold flex items-center justify-between" style={{ color: palette.textMuted }}>
                <span>Total Volume</span>
                <Calendar className="w-4 h-4" style={{ color: theme.accent }} />
              </div>
              <div className="text-2xl font-extrabold font-mono mt-1" style={{ color: palette.textPrimary }}>
                {stats.total || 0}
              </div>
            </div>

            <div className="dept-card p-4 rounded-2xl">
              <div className="text-[11px] uppercase font-semibold flex items-center justify-between" style={{ color: palette.textMuted }}>
                <span>Resolution Rate</span>
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              </div>
              <div
                className="text-2xl font-extrabold font-mono mt-1"
                style={{ color: isLight ? '#15803D' : '#34D399' }}
              >
                {stats.resolution_rate_pct || 0}%
              </div>
            </div>

            <div className="dept-card p-4 rounded-2xl">
              <div className="text-[11px] uppercase font-semibold flex items-center justify-between" style={{ color: palette.textMuted }}>
                <span>Avg Resolution Speed</span>
                <Clock className="w-4 h-4" style={{ color: theme.accent }} />
              </div>
              <div className="text-2xl font-extrabold font-mono mt-1" style={{ color: theme.accent }}>
                {stats.avg_resolution_hours != null ? `${stats.avg_resolution_hours}h` : '—'}
              </div>
            </div>

            <div className="dept-card p-4 rounded-2xl">
              <div className="text-[11px] uppercase font-semibold flex items-center justify-between" style={{ color: palette.textMuted }}>
                <span>Open Critical Cases</span>
                <AlertTriangle className="w-4 h-4 text-rose-500" />
              </div>
              <div
                className="text-2xl font-extrabold font-mono mt-1"
                style={{ color: isLight ? '#B91C1C' : '#F43F5E' }}
              >
                {stats.critical || 0}
              </div>
            </div>
          </div>

          {/* Trend Graph */}
          <div className="dept-panel rounded-2xl p-5">
            <h3 className="text-sm font-bold mb-4" style={{ color: palette.textPrimary }}>
              {config.charts.dailyTrendTitle} ({days} Days)
            </h3>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={charts.daily_trend || []} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={palette.border} vertical={false} />
                  <XAxis dataKey="label" tick={{ fill: palette.textMuted, fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fill: palette.textMuted, fontSize: 11 }} />
                  <Tooltip contentStyle={tooltipStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} />
                  <Legend wrapperStyle={{ fontSize: '11px' }} />
                  <Area type="monotone" dataKey="complaints" name="Incoming" stroke={theme.primary} fill={`rgba(${theme.primaryRgb}, 0.22)`} />
                  <Area type="monotone" dataKey="resolved" name="Resolved" stroke="#16A34A" fill="rgba(22, 163, 74, 0.16)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Category + Severity */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="dept-panel rounded-2xl p-5">
              <h3 className="text-sm font-bold mb-3" style={{ color: palette.textPrimary }}>
                {config.charts.analysisTitle}
              </h3>
              {(charts.category_breakdown || []).length === 0 ? (
                <div className="h-52 flex items-center justify-center text-xs" style={{ color: palette.textMuted }}>
                  No complaint categories recorded in this period.
                </div>
              ) : (
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={charts.category_breakdown} layout="vertical" margin={{ top: 4, right: 20, left: 10, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke={palette.border} horizontal={false} />
                      <XAxis type="number" allowDecimals={false} tick={{ fill: palette.textMuted, fontSize: 11 }} />
                      <YAxis type="category" dataKey="name" width={120} tick={{ fill: palette.textSecondary, fontSize: 11 }} />
                      <Tooltip contentStyle={tooltipStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} />
                      <Bar dataKey="value" name="Complaints" radius={[0, 6, 6, 0]} maxBarSize={22}>
                        {(charts.category_breakdown || []).map((entry, idx) => (
                          <Cell key={entry.name} fill={theme.chartPalette[idx % theme.chartPalette.length]} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="dept-panel rounded-2xl p-5">
              <h3 className="text-sm font-bold mb-3" style={{ color: palette.textPrimary }}>
                Ward / Area Distribution
              </h3>
              {(charts.area_breakdown || []).length === 0 ? (
                <div className="h-52 flex items-center justify-center text-xs" style={{ color: palette.textMuted }}>
                  No geographic area breakdown recorded yet.
                </div>
              ) : (
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={charts.area_breakdown} layout="vertical" margin={{ top: 4, right: 20, left: 10, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke={palette.border} horizontal={false} />
                      <XAxis type="number" allowDecimals={false} tick={{ fill: palette.textMuted, fontSize: 11 }} />
                      <YAxis type="category" dataKey="name" width={120} tick={{ fill: palette.textSecondary, fontSize: 11 }} />
                      <Tooltip contentStyle={tooltipStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} />
                      <Bar dataKey="value" name="Incidents" fill={theme.primary} radius={[0, 6, 6, 0]} maxBarSize={22} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
};
