import React, { useState, useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { getDepartmentDashboardConfig } from '../../config/departmentDashboards';
import { DepartmentHotspotMap } from '../../components/maps/DepartmentHotspotMap';
import { StatusBadge, SeverityBadge, UrgencyBadge, HandoverBadge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  BarChart,
  Bar,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import {
  Building2,
  ClipboardList,
  Wrench,
  BarChart3,
  Settings,
  ArrowRight,
  AlertTriangle,
  Bell,
  Clock,
  MapPin,
  TrendingUp,
  RefreshCw,
} from 'lucide-react';

export const DepartmentDashboard = () => {
  const { user } = useAuth();
  const { theme, palette, isLight } = useDepartmentTheme();
  const [data, setData] = useState(null);
  const [workOrders, setWorkOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const departmentName = user?.department_name || user?.name || theme.name;
  const config = useMemo(
    () => getDepartmentDashboardConfig(theme.name || departmentName),
    [theme.name, departmentName]
  );

  const loadDashboard = async (isManual = false) => {
    if (isManual) setRefreshing(true);
    try {
      const [dashRes, woRes] = await Promise.all([
        api.get('/department/dashboard?days=7'),
        api.get('/department/work-orders?status=ACTIVE').catch(() => ({ data: { items: [] } })),
      ]);
      setData(dashRes.data);
      setWorkOrders(woRes.data?.items || []);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, [departmentName]);

  const stats = data?.stats || {};
  const charts = data?.charts || {};
  const opSettings = data?.operational_settings || {};
  const recent = data?.recent_complaints || [];
  const activities = data?.recent_activities || [];
  const criticalAlerts = data?.critical_alerts || [];
  const mapPoints = data?.map_points || [];
  const incomingHandovers = data?.incoming_handovers || [];

  const getKpiDisplay = (kpi) => {
    if (kpi.source === 'setting') {
      const rawVal = opSettings[kpi.key];
      if (rawVal === undefined || rawVal === null || rawVal === '') {
        return { value: '—', hint: kpi.fallback || 'Configure in Settings', configured: false };
      }
      return { value: `${rawVal}${kpi.suffix || ''}`, hint: 'Live Dept Roster', configured: true };
    }
    const val = stats[kpi.key];
    if (val === undefined || val === null) {
      return { value: '—', hint: kpi.fallback || 'Awaiting data', configured: true };
    }
    return { value: `${val}${kpi.suffix || ''}`, hint: null, configured: true };
  };

  const getToneColor = (tone) => {
    if (tone === 'danger') return isLight ? '#B91C1C' : '#F43F5E';
    if (tone === 'success') return isLight ? '#15803D' : '#34D399';
    if (tone === 'warning') return isLight ? '#B45309' : '#FBBF24';
    if (tone === 'info') return isLight ? theme.primaryHover : theme.accent;
    if (tone === 'primary') return isLight ? theme.primary : theme.accent;
    return theme.accent;
  };

  const distributionData = useMemo(
    () => (charts.status_distribution || []).filter((d) => d.value > 0),
    [charts.status_distribution]
  );

  const analysisChartData = useMemo(() => {
    const titleLower = (config.charts?.analysisTitle || '').toLowerCase();
    if (titleLower.includes('severity')) return charts.severity_breakdown || [];
    if (titleLower.includes('ward') || titleLower.includes('area')) {
      return (charts.area_breakdown || []).length > 0
        ? charts.area_breakdown
        : (charts.category_breakdown || []);
    }
    if (titleLower.includes('trend')) {
      return (charts.weekly_trend || []).map((w) => ({ name: w.week, value: w.resolved }));
    }
    return (charts.category_breakdown || []).length > 0
      ? charts.category_breakdown
      : (charts.severity_breakdown || []);
  }, [charts, config.charts?.analysisTitle]);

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

  if (loading) {
    return (
      <div className="py-24 text-center text-xs" style={{ color: palette.textMuted }}>
        Loading {departmentName} Smart City workstation...
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* 1. Department Identity & Hero Banner with Background Image Overlay */}
      <div className="dept-header-banner relative rounded-2xl sm:rounded-3xl overflow-hidden">
        {theme.watermark?.image && (
          <div
            aria-hidden="true"
            className="absolute inset-0 bg-cover bg-center"
            style={{
              backgroundImage: `url(${theme.watermark.image})`,
              opacity: isLight ? 0.14 : 0.24,
              filter: isLight ? 'saturate(0.9)' : 'brightness(0.45)',
            }}
          />
        )}
        <div
          aria-hidden="true"
          className="absolute inset-0"
          style={{ background: palette.headerGradient }}
        />

        <div className="relative z-10 p-5 sm:p-6 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="flex items-start space-x-3.5">
            <div
              className="w-12 h-12 rounded-2xl flex items-center justify-center shrink-0 shadow-md"
              style={{
                backgroundColor: theme.primary,
                color: theme.onPrimary,
                boxShadow: `0 10px 22px -8px rgba(${theme.primaryRgb}, 0.5)`,
              }}
            >
              <Building2 className="w-6 h-6" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2 mb-1">
                <span
                  className="text-[10px] font-mono font-bold uppercase tracking-wider px-2 py-0.5 rounded-md border"
                  style={{
                    backgroundColor: palette.badgeBg,
                    color: palette.badgeText,
                    borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
                  }}
                >
                  {theme.unitLabel}
                </span>
                <span className="text-[11px] font-semibold" style={{ color: theme.accent }}>
                  {departmentName}
                </span>
              </div>
              <h2 className="text-xl sm:text-2xl font-extrabold tracking-tight" style={{ color: palette.textPrimary }}>
                {config.heroTitle}
              </h2>
              <p className="text-xs mt-1 max-w-2xl" style={{ color: palette.textSecondary }}>
                {config.heroSubtitle}
              </p>
            </div>
          </div>

          {/* 2. Quick Action Buttons */}
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Link to="/department/complaints">
              <Button variant="department" size="sm">
                <ClipboardList className="w-3.5 h-3.5 mr-1.5" />
                <span>Assigned ({stats.assigned || 0})</span>
              </Button>
            </Link>
            <Link to="/department/work-orders">
              <Button variant="secondary" size="sm">
                <Wrench className="w-3.5 h-3.5 mr-1.5" />
                <span>Work Orders ({workOrders.length})</span>
              </Button>
            </Link>
            <Link to="/department/reports">
              <Button variant="secondary" size="sm">
                <BarChart3 className="w-3.5 h-3.5 mr-1.5" />
                <span>Analytics</span>
              </Button>
            </Link>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => loadDashboard(true)}
              loading={refreshing}
              title="Refresh live data"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </Button>
          </div>
        </div>
      </div>

      {/* Incoming Critical Handover Requests */}
      {incomingHandovers.length > 0 && (
        <div className="dept-panel rounded-2xl p-4 sm:p-5 border-2 border-rose-500/60 bg-rose-500/5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-extrabold flex items-center gap-2 text-rose-500">
              <AlertTriangle className="w-4 h-4 animate-pulse" />
              <span>Incoming Critical Handover Requests Requiring Acknowledgement ({incomingHandovers.length})</span>
            </h3>
            <span className="text-[11px]" style={{ color: palette.textMuted }}>
              Explicit acknowledgement required before transfer completes
            </span>
          </div>
          <div className="space-y-2">
            {incomingHandovers.map((ho) => (
              <div
                key={ho.complaint_id}
                className="p-3.5 rounded-xl border flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                style={{ backgroundColor: palette.surfaceBg, borderColor: palette.border }}
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-bold" style={{ color: theme.accent }}>{ho.complaint_id}</span>
                    <UrgencyBadge urgency={ho.urgency || 'CRITICAL'} />
                    <HandoverBadge status={ho.handover_status} />
                  </div>
                  <div className="text-sm font-bold truncate" style={{ color: palette.textPrimary }}>
                    {ho.translated_title_en || ho.title}
                  </div>
                  <div className="text-[11px]" style={{ color: palette.textSecondary }}>
                    From: <b>{ho.pending_handover?.original_department_name || ho.department}</b> · Reason: {ho.pending_handover?.reason}
                  </div>
                </div>
                <Link to={`/department/complaints/${ho.complaint_id}`} className="shrink-0">
                  <Button variant="emergency" size="sm">
                    Inspect &amp; Acknowledge
                  </Button>
                </Link>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 3. Department-Specific 7 KPI Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-3">
        {config.kpis.map((kpi, idx) => {
          const disp = getKpiDisplay(kpi);
          const color = getToneColor(kpi.tone);
          const cardBody = (
            <div
              className="dept-card p-3.5 rounded-2xl h-full flex flex-col justify-between border-t-2 transition-transform hover:-translate-y-0.5"
              style={{ borderTopColor: idx === 0 ? theme.primary : palette.border }}
            >
              <div
                className="text-[11px] font-semibold uppercase tracking-wide leading-tight"
                style={{ color: palette.textMuted }}
              >
                {kpi.label}
              </div>
              <div className="mt-2 flex items-baseline justify-between gap-1">
                <span
                  className={`text-2xl font-extrabold font-mono ${kpi.pulse && Number(stats[kpi.key]) > 0 ? 'animate-pulse' : ''}`}
                  style={{ color }}
                >
                  {disp.value}
                </span>
              </div>
              {disp.hint && (
                <div className="text-[10px] mt-1 truncate" style={{ color: palette.textMuted }}>
                  {disp.hint}
                </div>
              )}
            </div>
          );

          return kpi.link ? (
            <Link key={kpi.label} to={kpi.link} className="block h-full">
              {cardBody}
            </Link>
          ) : (
            <div key={kpi.label} className="h-full">
              {cardBody}
            </div>
          );
        })}
      </div>

      {/* 4 & 6. Primary Charts: Distribution + Daily Activity Trend */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="dept-panel rounded-2xl p-4 sm:p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
              <BarChart3 className="w-4 h-4" style={{ color: theme.accent }} />
              <span>{config.charts.distributionTitle}</span>
            </h3>
            <span className="text-[10px] font-mono" style={{ color: palette.textMuted }}>
              Total: {stats.total || 0}
            </span>
          </div>
          {distributionData.length === 0 ? (
            <div className="h-56 flex items-center justify-center text-xs" style={{ color: palette.textMuted }}>
              No assigned complaints in this department queue yet.
            </div>
          ) : (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={distributionData}
                    dataKey="value"
                    nameKey="label"
                    cx="50%"
                    cy="50%"
                    innerRadius={48}
                    outerRadius={76}
                    paddingAngle={3}
                  >
                    {distributionData.map((entry, idx) => (
                      <Cell
                        key={entry.name}
                        fill={theme.chartPalette[idx % theme.chartPalette.length]}
                      />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={tooltipStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} />
                  <Legend wrapperStyle={{ fontSize: '11px', color: palette.textSecondary }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="dept-panel rounded-2xl p-4 sm:p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
              <TrendingUp className="w-4 h-4" style={{ color: theme.accent }} />
              <span>{config.charts.dailyTrendTitle}</span>
            </h3>
            <span className="text-[10px] font-mono" style={{ color: palette.textMuted }}>
              Last 7 Days
            </span>
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={charts.daily_trend || []} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={palette.border} vertical={false} />
                <XAxis dataKey="label" tick={{ fill: palette.textMuted, fontSize: 11 }} axisLine={{ stroke: palette.border }} />
                <YAxis allowDecimals={false} tick={{ fill: palette.textMuted, fontSize: 11 }} axisLine={false} />
                <Tooltip contentStyle={tooltipStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                <Area
                  type="monotone"
                  dataKey="complaints"
                  name="Incoming"
                  stroke={theme.primary}
                  fill={`rgba(${theme.primaryRgb}, 0.22)`}
                  strokeWidth={2}
                />
                <Area
                  type="monotone"
                  dataKey="resolved"
                  name="Resolved"
                  stroke="#16A34A"
                  fill="rgba(22, 163, 74, 0.16)"
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* 5 & Additional Operational Panels: Geographical Hotspot Map + Department Operational Modules */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7">
          <DepartmentHotspotMap
            points={mapPoints}
            title={config.mapTitle}
            subtitle={config.mapSubtitle}
            heightClass="h-80"
          />
        </div>

        <div className="lg:col-span-5 space-y-4">
          {config.panels.map((panel) => {
            if (panel.type === 'facilities') {
              const items =
                (opSettings.facilities && opSettings.facilities.length > 0
                  ? opSettings.facilities.map((name) => ({ name, count: null }))
                  : (charts.area_breakdown || []).slice(0, 5));
              return (
                <div key={panel.title} className="dept-card rounded-2xl p-4">
                  <div className="flex items-center justify-between mb-2">
                    <h4 className="text-xs font-bold flex items-center gap-1.5" style={{ color: palette.textPrimary }}>
                      <MapPin className="w-3.5 h-3.5" style={{ color: theme.accent }} />
                      <span>{panel.title}</span>
                    </h4>
                    <Link to="/department/settings" className="text-[10px] font-semibold" style={{ color: theme.accent }}>
                      Manage
                    </Link>
                  </div>
                  {items.length === 0 ? (
                    <p className="text-[11px]" style={{ color: palette.textMuted }}>
                      {panel.emptyText}
                    </p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {items.map((loc) => (
                        <span
                          key={loc.name}
                          className="text-[11px] px-2.5 py-1 rounded-lg border font-medium"
                          style={{
                            backgroundColor: palette.subtleBg,
                            borderColor: palette.border,
                            color: palette.textPrimary,
                          }}
                        >
                          {loc.name}
                          {loc.value != null ? ` (${loc.value})` : ''}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            }

            if (panel.type === 'resource_status') {
              const countVal = opSettings[panel.resourceKey];
              return (
                <div key={panel.title} className="dept-card rounded-2xl p-4 flex items-center justify-between gap-3">
                  <div>
                    <h4 className="text-xs font-bold" style={{ color: palette.textPrimary }}>
                      {panel.title}
                    </h4>
                    <p className="text-[11px] mt-0.5" style={{ color: palette.textMuted }}>
                      {countVal !== undefined && countVal !== null
                        ? `${panel.label}: ${countVal}`
                        : 'Configure unit capacity in Department Settings'}
                    </p>
                  </div>
                  <Link
                    to="/department/settings"
                    className="inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg border shrink-0"
                    style={{
                      backgroundColor: palette.badgeBg,
                      color: palette.badgeText,
                      borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
                    }}
                  >
                    <Settings className="w-3 h-3" />
                    <span>{countVal !== undefined && countVal !== null ? countVal : 'Setup'}</span>
                  </Link>
                </div>
              );
            }

            return (
              <div key={panel.title} className="dept-card rounded-2xl p-4">
                <div className="flex items-center justify-between mb-2">
                  <h4 className="text-xs font-bold flex items-center gap-1.5" style={{ color: palette.textPrimary }}>
                    <Wrench className="w-3.5 h-3.5" style={{ color: theme.accent }} />
                    <span>{panel.title}</span>
                  </h4>
                  <Link to="/department/work-orders" className="text-[10px] font-semibold" style={{ color: theme.accent }}>
                    All Orders
                  </Link>
                </div>
                {workOrders.length === 0 ? (
                  <p className="text-[11px]" style={{ color: palette.textMuted }}>
                    {panel.emptyText}
                  </p>
                ) : (
                  <div className="space-y-1.5">
                    {workOrders.slice(0, 3).map((wo) => (
                      <Link
                        key={wo.complaint_id}
                        to={`/department/complaints/${wo.complaint_id}`}
                        className="flex items-center justify-between px-2.5 py-1.5 rounded-xl border text-xs transition hover:opacity-90"
                        style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
                      >
                        <span className="truncate pr-2 font-medium" style={{ color: palette.textPrimary }}>
                          <span className="font-mono text-[10px] mr-1.5" style={{ color: theme.accent }}>
                            {wo.complaint_id}
                          </span>
                          {wo.translated_title_en || wo.title}
                        </span>
                        <StatusBadge status={wo.status} />
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* 7. Secondary Analytics: Performance + Severity/Category Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="dept-panel rounded-2xl p-4 sm:p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
              <TrendingUp className="w-4 h-4" style={{ color: theme.accent }} />
              <span>{config.charts.performanceTitle}</span>
            </h3>
            <span className="text-[10px] font-mono" style={{ color: palette.textMuted }}>
              Resolution Rate: {stats.resolution_rate_pct || 0}%
            </span>
          </div>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={charts.weekly_trend || []} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={palette.border} vertical={false} />
                <XAxis dataKey="week" tick={{ fill: palette.textMuted, fontSize: 11 }} axisLine={{ stroke: palette.border }} />
                <YAxis allowDecimals={false} tick={{ fill: palette.textMuted, fontSize: 11 }} axisLine={false} />
                <Tooltip contentStyle={tooltipStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                <Bar dataKey="complaints" name="Assigned" fill={theme.primary} radius={[6, 6, 0, 0]} maxBarSize={36} />
                <Bar dataKey="resolved" name="Resolved" fill="#16A34A" radius={[6, 6, 0, 0]} maxBarSize={36} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="dept-panel rounded-2xl p-4 sm:p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
              <BarChart3 className="w-4 h-4" style={{ color: theme.accent }} />
              <span>{config.charts.analysisTitle}</span>
            </h3>
            <Link to="/department/reports" className="text-[11px] font-semibold" style={{ color: theme.accent }}>
              Full Report &rarr;
            </Link>
          </div>
          {analysisChartData.length === 0 ? (
            <div className="h-52 flex items-center justify-center text-xs" style={{ color: palette.textMuted }}>
              No breakdown metrics recorded yet.
            </div>
          ) : (
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={analysisChartData} layout="vertical" margin={{ top: 4, right: 18, left: 6, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={palette.border} horizontal={false} />
                  <XAxis type="number" allowDecimals={false} tick={{ fill: palette.textMuted, fontSize: 11 }} />
                  <YAxis type="category" dataKey="name" width={115} tick={{ fill: palette.textSecondary, fontSize: 11 }} />
                  <Tooltip contentStyle={tooltipStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} />
                  <Bar dataKey="value" name="Cases" radius={[0, 6, 6, 0]} maxBarSize={22}>
                    {analysisChartData.map((entry, idx) => (
                      <Cell key={entry.name} fill={theme.chartPalette[idx % theme.chartPalette.length]} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* 8 & 9. Recent Activities Timeline + Critical Alerts & Notifications */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="dept-panel rounded-2xl p-4 sm:p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
              <Clock className="w-4 h-4" style={{ color: theme.accent }} />
              <span>{config.activitiesTitle}</span>
            </h3>
            <Link to="/department/work-orders" className="text-[11px] font-semibold" style={{ color: theme.accent }}>
              Work Logs
            </Link>
          </div>
          {activities.length === 0 ? (
            <div className="py-10 text-center text-xs" style={{ color: palette.textMuted }}>
              No recent department activities logged yet.
            </div>
          ) : (
            <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
              {activities.map((act, idx) => (
                <Link
                  key={`${act.complaint_id}-${idx}`}
                  to={`/department/complaints/${act.complaint_id}`}
                  className="block p-3 rounded-xl border transition hover:opacity-90"
                  style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
                >
                  <div className="flex items-center justify-between gap-2 text-[11px]">
                    <span className="font-mono font-bold" style={{ color: theme.accent }}>
                      {act.complaint_id} · {act.event?.replace(/_/g, ' ')}
                    </span>
                    <span style={{ color: palette.textMuted }}>
                      {act.timestamp ? new Date(act.timestamp).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }) : ''}
                    </span>
                  </div>
                  <div className="text-xs font-semibold mt-0.5 truncate" style={{ color: palette.textPrimary }}>
                    {act.title}
                  </div>
                  {act.notes && (
                    <div className="text-[11px] mt-0.5 line-clamp-1" style={{ color: palette.textSecondary }}>
                      {act.notes}
                    </div>
                  )}
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="dept-panel rounded-2xl p-4 sm:p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
              <AlertTriangle className="w-4 h-4 text-rose-500" />
              <span>Critical Alerts &amp; Notifications</span>
            </h3>
            <Link
              to="/department/notifications"
              className="text-[11px] font-semibold inline-flex items-center gap-1"
              style={{ color: theme.accent }}
            >
              <Bell className="w-3 h-3" />
              <span>All ({data?.unread_notifications || 0} unread)</span>
            </Link>
          </div>
          {criticalAlerts.length === 0 ? (
            <div className="py-10 text-center text-xs" style={{ color: palette.textMuted }}>
              No critical or high-severity alerts open in your department.
            </div>
          ) : (
            <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
              {criticalAlerts.map((al) => (
                <Link
                  key={al.complaint_id}
                  to={`/department/complaints/${al.complaint_id}`}
                  className="block p-3 rounded-xl border transition hover:opacity-90"
                  style={{ backgroundColor: palette.subtleBg, borderColor: palette.border }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-mono text-xs font-bold" style={{ color: theme.accent }}>
                      {al.complaint_id}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <SeverityBadge severity={al.severity} />
                      <StatusBadge status={al.status} />
                    </div>
                  </div>
                  <div className="text-xs font-semibold mt-1 truncate" style={{ color: palette.textPrimary }}>
                    {al.title}
                  </div>
                  <div className="text-[11px] mt-0.5 truncate" style={{ color: palette.textMuted }}>
                    {al.address}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Recent Assigned Complaints Queue */}
      <div className="dept-panel p-5 rounded-2xl">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-sm font-bold flex items-center space-x-2" style={{ color: palette.textPrimary }}>
            <ClipboardList className="w-4 h-4" style={{ color: theme.accent }} />
            <span>Active Department Work Queue</span>
          </h3>
          <Link
            to="/department/complaints"
            className="text-xs font-semibold flex items-center space-x-1 transition-opacity hover:opacity-80"
            style={{ color: theme.accent }}
          >
            <span>View All Assigned</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        {recent.length === 0 ? (
          <div className="text-center py-10 text-xs" style={{ color: palette.textMuted }}>
            No active complaints currently assigned to {departmentName}.
          </div>
        ) : (
          <div className="divide-y" style={{ borderColor: palette.border }}>
            {recent.map((c) => {
              const isHighUrgency =
                c.auto_routed ||
                ['CRITICAL', 'IMMEDIATE', 'VERY HIGH'].includes((c.urgency || '').toUpperCase()) ||
                ['CRITICAL', 'VERY HIGH'].includes((c.priority || '').toUpperCase());
              return (
              <div
                key={c.complaint_id}
                className={`py-3.5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 ${
                  isHighUrgency ? 'pl-3 border-l-4' : ''
                }`}
                style={{
                  borderColor: palette.border,
                  borderLeftColor: isHighUrgency ? theme.primary : undefined,
                }}
              >
                <div className="space-y-1 min-w-0">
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
                  <h4
                    className="text-sm font-semibold flex flex-wrap items-center gap-2"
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
                  </h4>
                  <p className="text-xs line-clamp-1 max-w-2xl" style={{ color: palette.textSecondary }}>
                    {c.translated_text_en || c.original_text}
                  </p>
                  <div className="text-[11px] flex flex-wrap gap-3" style={{ color: palette.textMuted }}>
                    <span>Location: {c.location?.address || 'GPS Logged'}</span>
                    <span>AI Dept: {c.predicted_department || c.ai_prediction?.primary_department || c.department}</span>
                    <span>Submitted: {c.created_at ? new Date(c.created_at).toLocaleString() : 'Recent'}</span>
                  </div>
                </div>

                <Link to={`/department/complaints/${c.complaint_id}`} className="shrink-0">
                  <Button variant="department" size="sm">
                    Manage Case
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
