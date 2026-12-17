import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import { getDepartmentTheme } from '../../config/departmentThemes';
import { DepartmentWatermark } from '../../components/ui/DepartmentWatermark';
import { useTheme } from '../../context/ThemeContext';
import { StatusBadge, SeverityBadge, PriorityBadge } from '../../components/ui/Badge';
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer,
  PieChart, Pie, Cell, Legend, CartesianGrid, LabelList
} from 'recharts';
import { Building2, Layers, AlertOctagon, CheckCircle2, RefreshCw, Eye, Flame, TrendingUp } from 'lucide-react';

const SEV_COLORS = {
  CRITICAL: '#f43f5e',
  HIGH: '#fb923c',
  MEDIUM: '#fbbf24',
  LOW: '#34d399'
};

const STATUS_COLORS = {
  SUBMITTED: '#38bdf8',
  UNDER_REVIEW: '#fbbf24',
  ASSIGNED: '#818cf8',
  ACCEPTED: '#22d3ee',
  IN_PROGRESS: '#c084fc',
  ON_HOLD: '#fb923c',
  RESOLVED: '#34d399',
  CLOSED: '#94a3b8'
};

const CAT_COLORS = ['#38bdf8', '#c084fc', '#34d399', '#fbbf24', '#f43f5e', '#818cf8', '#f472b6', '#2dd4bf'];

const shortDeptName = (name = '') =>
  name
    .replace(' & Infrastructure', '')
    .replace(' & Sewerage', '')
    .replace(' & Power', '')
    .replace(' & Sanitation', '')
    .replace(' & Emergency Services', '')
    .replace(' & Police', '')
    .replace(' & Parks', '');

const CustomChartTooltip = ({ active, payload, label }) => {
  const { isLight } = useTheme();
  if (!active || !payload || payload.length === 0) return null;
  const nonZero = payload.filter((p) => Number(p.value) > 0);
  const items = nonZero.length > 0 ? nonZero : payload;
  const fullLabel = payload[0]?.payload?.department || payload[0]?.payload?.name || label;
  const total = items.reduce((acc, p) => acc + (Number(p.value) || 0), 0);

  return (
    <div
      className={`backdrop-blur-xl border rounded-2xl px-3.5 py-2.5 shadow-2xl text-xs min-w-[180px] ${
        isLight
          ? 'bg-white/95 border-slate-300 text-slate-800 shadow-slate-900/15'
          : 'bg-slate-950/95 border-slate-700/80 text-white shadow-black/60'
      }`}
    >
      <div
        className={`font-bold border-b pb-1.5 mb-2 flex items-center justify-between gap-3 ${
          isLight ? 'text-slate-900 border-slate-200' : 'text-white border-slate-800'
        }`}
      >
        <span className="truncate max-w-[200px]">{fullLabel}</span>
        {items.length > 1 && <span className="font-mono text-civic-400">Total: {total}</span>}
      </div>
      <div className="space-y-1">
        {items.map((entry, idx) => (
          <div key={idx} className="flex items-center justify-between gap-4">
            <div className="flex items-center space-x-2">
              <span
                className="w-2.5 h-2.5 rounded-full shrink-0"
                style={{ backgroundColor: entry.color || entry.payload?.fill || '#38bdf8' }}
              />
              <span className={isLight ? 'text-slate-600' : 'text-slate-300'}>
                {String(entry.name).replace('_', ' ')}
              </span>
            </div>
            <span className={`font-mono font-bold ${isLight ? 'text-slate-900' : 'text-white'}`}>{entry.value}</span>
          </div>
        ))}
      </div>
    </div>
  );
};

export const DepartmentInsights = () => {
  const { colorMode, isLight } = useTheme();
  const [data, setData] = useState(null);
  const [selectedDept, setSelectedDept] = useState('ALL');
  const [loading, setLoading] = useState(true);

  const fetchInsights = async () => {
    setLoading(true);
    try {
      const res = await api.get('/admin/department-insights');
      setData(res.data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchInsights();
  }, []);

  if (loading) {
    return <div className="text-center py-24 text-slate-400 text-xs">Loading department-wise insights...</div>;
  }

  const departments = data?.departments || [];
  const activeDeptObj = selectedDept === 'ALL'
    ? null
    : departments.find((d) => d.department === selectedDept);

  const visibleDepartments = activeDeptObj ? [activeDeptObj] : departments;

  const severityChartData = (activeDeptObj
    ? (data?.severity_chart || []).filter((d) => d.department === selectedDept)
    : (data?.severity_chart || [])
  ).map((d) => ({ ...d, shortName: shortDeptName(d.department) }));

  const statusChartData = (activeDeptObj
    ? (data?.status_chart || []).filter((d) => d.department === selectedDept)
    : (data?.status_chart || [])
  ).map((d) => ({ ...d, shortName: shortDeptName(d.department) }));

  const categoryChartData = activeDeptObj
    ? (activeDeptObj.by_category || [])
    : (data?.category_chart || []);

  const pieSeverityData = (activeDeptObj ? activeDeptObj.by_severity : (data?.overall_severity || []))
    .filter((item) => item.value > 0);

  const pieStatusData = (activeDeptObj ? activeDeptObj.by_status : (data?.overall_status || []))
    .filter((item) => item.value > 0);

  const totalCount = visibleDepartments.reduce((sum, d) => sum + (d.total || 0), 0);
  const criticalHighCount = visibleDepartments.reduce((sum, d) => {
    const sevMap = Object.fromEntries((d.by_severity || []).map((s) => [s.name, s.value]));
    return sum + (sevMap.CRITICAL || 0) + (sevMap.HIGH || 0);
  }, 0);
  const activeCount = visibleDepartments.reduce((sum, d) => {
    const stMap = Object.fromEntries((d.by_status || []).map((s) => [s.name, s.value]));
    return sum + (stMap.SUBMITTED || 0) + (stMap.UNDER_REVIEW || 0) + (stMap.ASSIGNED || 0) + (stMap.ACCEPTED || 0) + (stMap.IN_PROGRESS || 0) + (stMap.ON_HOLD || 0);
  }, 0);
  const resolvedCount = visibleDepartments.reduce((sum, d) => {
    const stMap = Object.fromEntries((d.by_status || []).map((s) => [s.name, s.value]));
    return sum + (stMap.RESOLVED || 0) + (stMap.CLOSED || 0);
  }, 0);
  const criticalPct = totalCount > 0 ? Math.round((criticalHighCount / totalCount) * 100) : 0;
  const resolvedPct = totalCount > 0 ? Math.round((resolvedCount / totalCount) * 100) : 0;
  const activeDeptTheme = selectedDept !== 'ALL' ? getDepartmentTheme(selectedDept) : null;
  const activeCatPalette = activeDeptTheme ? activeDeptTheme.chartPalette : CAT_COLORS;
  const gridStroke = isLight ? '#e2e8f0' : '#1e293b';
  const tickFill = isLight ? '#4B5563' : '#CBD5E1';
  const labelFill = isLight ? '#1F2937' : '#F9FAFB';
  const pieStroke = isLight ? '#ffffff' : '#0f172a';

  return (
    <div className="relative">
      {activeDeptTheme && <DepartmentWatermark department={activeDeptTheme.name} colorMode={colorMode} />}
      <div className="relative z-10 space-y-6">
      {/* Header */}
      <div
        className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 rounded-3xl p-5 border transition-all duration-300"
        style={
          activeDeptTheme
            ? {
                background: (isLight ? activeDeptTheme.light : activeDeptTheme.dark).headerGradient,
                borderColor: `rgba(${activeDeptTheme.primaryRgb}, 0.45)`,
              }
            : {
                backgroundColor: isLight ? 'rgba(255, 255, 255, 0.94)' : 'rgba(15, 23, 42, 0.55)',
                borderColor: isLight ? '#cbd5e1' : '#1e293b',
              }
        }
      >
        <div>
          <div className="flex flex-wrap items-center gap-2">
            {activeDeptTheme && (
              <span
                className="text-[10px] font-mono font-bold uppercase px-2 py-0.5 rounded border"
                style={{
                  backgroundColor: (isLight ? activeDeptTheme.light : activeDeptTheme.dark).badgeBg,
                  color: (isLight ? activeDeptTheme.light : activeDeptTheme.dark).badgeText,
                  borderColor: `rgba(${activeDeptTheme.primaryRgb}, 0.4)`,
                }}
              >
                {activeDeptTheme.unitLabel}
              </span>
            )}
            <h2 className="text-2xl font-extrabold text-white tracking-tight flex items-center space-x-2">
              <span>
                {activeDeptTheme ? `${activeDeptTheme.name} — Insights` : 'Department-Wise Complaints & Insights'}
              </span>
            </h2>
          </div>
          <p className="text-xs text-slate-300 mt-1">
            Click any department pill or chart bar to dynamically focus its categories, severity profile, and theme
          </p>
        </div>

        <button
          onClick={fetchInsights}
          className="inline-flex items-center space-x-1.5 px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-slate-200 hover:bg-slate-800 hover:text-white self-start sm:self-auto transition"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh Live Data</span>
        </button>
      </div>

      {/* Department Filter Pills */}
      <div className="flex flex-wrap gap-2 text-xs">
        <button
          onClick={() => setSelectedDept('ALL')}
          className={`px-3.5 py-1.5 rounded-xl font-semibold transition ${
            selectedDept === 'ALL'
              ? 'bg-civic-600 text-white shadow-lg shadow-civic-950/60'
              : 'bg-slate-900 text-slate-400 hover:text-white border border-slate-800'
          }`}
        >
          All Departments ({departments.length})
        </button>
        {departments.map((d) => {
          const dTheme = getDepartmentTheme(d.department);
          const isSelected = selectedDept === d.department;
          return (
            <button
              key={d.department}
              onClick={() => setSelectedDept(isSelected ? 'ALL' : d.department)}
              className="px-3 py-1.5 rounded-xl font-medium transition inline-flex items-center gap-2 border"
              style={
                isSelected
                  ? {
                      backgroundColor: dTheme.primary,
                      color: dTheme.onPrimary,
                      borderColor: dTheme.primary,
                      fontWeight: 700,
                      boxShadow: `0 8px 20px -6px rgba(${dTheme.primaryRgb}, 0.65)`,
                    }
                  : {
                      backgroundColor: isLight ? '#ffffff' : '#0f172a',
                      color: isLight ? '#1e293b' : '#cbd5e1',
                      borderColor: `rgba(${dTheme.primaryRgb}, 0.35)`,
                    }
              }
            >
              <span
                className="w-2 h-2 rounded-full shrink-0"
                style={{ backgroundColor: isSelected ? dTheme.onPrimary : dTheme.primary }}
              />
              <span>{d.department}</span>
              <span className="font-mono opacity-80">({d.total})</span>
            </button>
          );
        })}
      </div>

      {/* Attention-Grabbing KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div
          className="glass-card p-5 rounded-2xl border border-slate-800 border-t-2 relative overflow-hidden transition-colors"
          style={{
            borderTopColor: activeDeptTheme ? activeDeptTheme.primary : '#0ea5e9',
          }}
        >
          <div
            className="absolute -right-4 -top-4 w-20 h-20 rounded-full blur-2xl pointer-events-none"
            style={{
              backgroundColor: activeDeptTheme ? `rgba(${activeDeptTheme.primaryRgb}, 0.18)` : 'rgba(14, 165, 233, 0.1)',
            }}
          />
          <div className="text-xs text-slate-400 mb-1 flex items-center justify-between">
            <span>Total Complaints</span>
            <Layers
              className="w-4 h-4"
              style={{ color: activeDeptTheme ? activeDeptTheme.accent : '#38bdf8' }}
            />
          </div>
          <div className="text-3xl font-extrabold text-white font-mono">{totalCount}</div>
          <div className="text-[11px] text-slate-400 mt-1">{visibleDepartments.length} department(s)</div>
        </div>

        <div className="glass-card p-5 rounded-2xl border border-slate-800 border-t-2 border-t-rose-500/80 relative overflow-hidden">
          <div className="absolute -right-4 -top-4 w-20 h-20 bg-rose-500/15 rounded-full blur-2xl pointer-events-none" />
          <div className="text-xs text-slate-400 mb-1 flex items-center justify-between">
            <span>Critical &amp; High Risk</span>
            <Flame className="w-4 h-4 text-rose-400" />
          </div>
          <div className="text-3xl font-extrabold text-rose-400 font-mono">{criticalHighCount}</div>
          <div className="text-[11px] text-rose-300/80 mt-1 font-mono">{criticalPct}% of workload</div>
        </div>

        <div className="glass-card p-5 rounded-2xl border border-slate-800 border-t-2 border-t-amber-500/80 relative overflow-hidden">
          <div className="absolute -right-4 -top-4 w-20 h-20 bg-amber-500/10 rounded-full blur-2xl pointer-events-none" />
          <div className="text-xs text-slate-400 mb-1 flex items-center justify-between">
            <span>Active Queue</span>
            <AlertOctagon className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-3xl font-extrabold text-amber-400 font-mono">{activeCount}</div>
          <div className="text-[11px] text-slate-500 mt-1">In pipeline / progress</div>
        </div>

        <div className="glass-card p-5 rounded-2xl border border-slate-800 border-t-2 border-t-emerald-500/80 relative overflow-hidden">
          <div className="absolute -right-4 -top-4 w-20 h-20 bg-emerald-500/10 rounded-full blur-2xl pointer-events-none" />
          <div className="text-xs text-slate-400 mb-1 flex items-center justify-between">
            <span>Resolved / Closed</span>
            <TrendingUp className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-3xl font-extrabold text-emerald-400 font-mono">{resolvedCount}</div>
          <div className="text-[11px] text-emerald-300/80 mt-1 font-mono">{resolvedPct}% completion rate</div>
        </div>
      </div>

      {/* Primary Charts Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Horizontal Stacked Severity Graph by Department */}
        <div className="glass-panel p-6 rounded-3xl border border-slate-800 shadow-xl shadow-black/20">
          <div className="flex items-center justify-between mb-1">
            <h3 className="text-sm font-bold text-white flex items-center space-x-2">
              <span className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
              <span>Department Severity Pressure</span>
            </h3>
            <AlertOctagon className="w-4 h-4 text-rose-400" />
          </div>
          <p className="text-[11px] text-slate-400 mb-4">Stacked breakdown of Critical, High, Medium, and Low cases</p>

          <div className="h-80 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={severityChartData}
                layout="vertical"
                margin={{ top: 5, right: 32, left: 10, bottom: 5 }}
                onClick={(state) => {
                  const dept = state?.activePayload?.[0]?.payload?.department;
                  if (dept) setSelectedDept(selectedDept === dept ? 'ALL' : dept);
                }}
              >
                <defs>
                  <linearGradient id="gradCritical" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#e11d48" />
                    <stop offset="100%" stopColor="#fb7185" />
                  </linearGradient>
                  <linearGradient id="gradHigh" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#ea580c" />
                    <stop offset="100%" stopColor="#fdba74" />
                  </linearGradient>
                  <linearGradient id="gradMedium" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#d97706" />
                    <stop offset="100%" stopColor="#fde047" />
                  </linearGradient>
                  <linearGradient id="gradLow" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#059669" />
                    <stop offset="100%" stopColor="#6ee7b7" />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} horizontal={false} />
                <XAxis type="number" stroke={tickFill} tick={{ fontSize: 11, fill: tickFill }} allowDecimals={false} />
                <YAxis type="category" dataKey="shortName" width={115} stroke={tickFill} tick={{ fontSize: 11, fill: tickFill }} />
                <Tooltip content={<CustomChartTooltip />} cursor={{ fill: 'rgba(56, 189, 248, 0.06)' }} />
                <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '8px' }} />
                <Bar dataKey="CRITICAL" stackId="sev" fill="url(#gradCritical)" animationDuration={700} className="cursor-pointer" />
                <Bar dataKey="HIGH" stackId="sev" fill="url(#gradHigh)" animationDuration={700} className="cursor-pointer" />
                <Bar dataKey="MEDIUM" stackId="sev" fill="url(#gradMedium)" animationDuration={700} className="cursor-pointer" />
                <Bar dataKey="LOW" stackId="sev" fill="url(#gradLow)" radius={[0, 6, 6, 0]} animationDuration={700} className="cursor-pointer">
                  <LabelList dataKey="total" position="right" fill={labelFill} fontSize={11} fontWeight={700} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Horizontal Stacked Complaint Status Graph by Department */}
        <div className="glass-panel p-6 rounded-3xl border border-slate-800 shadow-xl shadow-black/20">
          <div className="flex items-center justify-between mb-1">
            <h3 className="text-sm font-bold text-white flex items-center space-x-2">
              <span className="w-2 h-2 rounded-full bg-emerald-400" />
              <span>Department Status Pipeline</span>
            </h3>
            <CheckCircle2 className="w-4 h-4 text-emerald-400" />
          </div>
          <p className="text-[11px] text-slate-400 mb-4">Lifecycle progression from Submitted to Resolved across departments</p>

          <div className="h-80 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={statusChartData}
                layout="vertical"
                margin={{ top: 5, right: 32, left: 10, bottom: 5 }}
                onClick={(state) => {
                  const dept = state?.activePayload?.[0]?.payload?.department;
                  if (dept) setSelectedDept(selectedDept === dept ? 'ALL' : dept);
                }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} horizontal={false} />
                <XAxis type="number" stroke={tickFill} tick={{ fontSize: 11, fill: tickFill }} allowDecimals={false} />
                <YAxis type="category" dataKey="shortName" width={115} stroke={tickFill} tick={{ fontSize: 11, fill: tickFill }} />
                <Tooltip content={<CustomChartTooltip />} cursor={{ fill: 'rgba(16, 185, 129, 0.06)' }} />
                <Legend wrapperStyle={{ fontSize: '10px', paddingTop: '8px' }} />
                {Object.keys(STATUS_COLORS).map((st, idx, arr) => (
                  <Bar
                    key={st}
                    dataKey={st}
                    name={st.replace('_', ' ')}
                    stackId="status"
                    fill={STATUS_COLORS[st]}
                    radius={idx === arr.length - 1 ? [0, 6, 6, 0] : [0, 0, 0, 0]}
                    animationDuration={700}
                    className="cursor-pointer"
                  >
                    {idx === arr.length - 1 && (
                      <LabelList dataKey="total" position="right" fill={labelFill} fontSize={11} fontWeight={700} />
                    )}
                  </Bar>
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Categories Gradient Bar Chart */}
        <div className="glass-panel p-6 rounded-3xl border border-slate-800 shadow-xl shadow-black/20">
          <div className="flex items-center justify-between mb-1">
            <h3 className="text-sm font-bold text-white flex items-center space-x-2">
              <span className="w-2 h-2 rounded-full bg-sky-400" />
              <span>Complaint Categories {selectedDept === 'ALL' ? '(All Departments)' : `(${shortDeptName(selectedDept)})`}</span>
            </h3>
            <Layers className="w-4 h-4 text-sky-400" />
          </div>
          <p className="text-[11px] text-slate-400 mb-4">Top civic issue categories ranked by complaint volume</p>

          {categoryChartData.length === 0 ? (
            <div className="h-64 flex items-center justify-center text-xs text-slate-500">No category data recorded yet.</div>
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={categoryChartData} layout="vertical" margin={{ top: 5, right: 32, left: 10, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} horizontal={false} />
                  <XAxis type="number" stroke={tickFill} tick={{ fontSize: 11, fill: tickFill }} allowDecimals={false} />
                  <YAxis type="category" dataKey="name" width={135} stroke={tickFill} tick={{ fontSize: 11, fill: tickFill }} />
                  <Tooltip content={<CustomChartTooltip />} cursor={{ fill: 'rgba(192, 132, 252, 0.08)' }} />
                  <Bar dataKey="value" name="Complaints" radius={[0, 8, 8, 0]} barSize={22} animationDuration={700}>
                    {categoryChartData.map((_, idx) => (
                      <Cell key={idx} fill={activeCatPalette[idx % activeCatPalette.length]} />
                    ))}
                    <LabelList dataKey="value" position="right" fill={labelFill} fontSize={11} fontWeight={700} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        {/* Severity & Status Dual Donuts with Center KPI Callouts */}
        <div className="glass-panel p-6 rounded-3xl border border-slate-800 shadow-xl shadow-black/20">
          <div className="flex items-center justify-between mb-1">
            <h3 className="text-sm font-bold text-white flex items-center space-x-2">
              <span
                className="w-2 h-2 rounded-full"
                style={{ backgroundColor: activeDeptTheme ? activeDeptTheme.accent : '#38bdf8' }}
              />
              <span>Severity &amp; Status Share {selectedDept === 'ALL' ? '(Overall)' : `(${shortDeptName(selectedDept)})`}</span>
            </h3>
            <Building2
              className="w-4 h-4"
              style={{ color: activeDeptTheme ? activeDeptTheme.accent : '#38bdf8' }}
            />
          </div>
          <p className="text-[11px] text-slate-400 mb-4">Proportional risk and status split with live counts</p>

          {pieSeverityData.length === 0 && pieStatusData.length === 0 ? (
            <div className="h-64 flex items-center justify-center text-xs text-slate-500">No complaints recorded for this selection.</div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {/* Severity Donut */}
              <div className="relative h-64">
                <div className="text-[11px] font-semibold text-slate-300 text-center mb-1">By Severity</div>
                <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none pb-4">
                  <span className="text-xl font-black text-white font-mono">{totalCount}</span>
                  <span className="text-[9px] uppercase tracking-wider text-slate-400">Total</span>
                </div>
                <ResponsiveContainer width="100%" height="90%">
                  <PieChart>
                    <Pie
                      data={pieSeverityData}
                      cx="50%"
                      cy="48%"
                      innerRadius={44}
                      outerRadius={68}
                      paddingAngle={4}
                      stroke={pieStroke}
                      strokeWidth={2}
                      dataKey="value"
                      animationDuration={700}
                    >
                      {pieSeverityData.map((entry, idx) => (
                        <Cell key={idx} fill={SEV_COLORS[entry.name] || CAT_COLORS[idx % CAT_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip content={<CustomChartTooltip />} />
                    <Legend wrapperStyle={{ fontSize: '10px' }} />
                  </PieChart>
                </ResponsiveContainer>
              </div>

              {/* Status Donut */}
              <div className="relative h-64">
                <div className="text-[11px] font-semibold text-slate-300 text-center mb-1">By Status</div>
                <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none pb-4">
                  <span className="text-xl font-black text-emerald-400 font-mono">{resolvedPct}%</span>
                  <span className="text-[9px] uppercase tracking-wider text-slate-400">Resolved</span>
                </div>
                <ResponsiveContainer width="100%" height="90%">
                  <PieChart>
                    <Pie
                      data={pieStatusData}
                      cx="50%"
                      cy="48%"
                      innerRadius={44}
                      outerRadius={68}
                      paddingAngle={4}
                      stroke={pieStroke}
                      strokeWidth={2}
                      dataKey="value"
                      animationDuration={700}
                    >
                      {pieStatusData.map((entry, idx) => (
                        <Cell key={idx} fill={STATUS_COLORS[entry.name] || CAT_COLORS[idx % CAT_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip content={<CustomChartTooltip />} />
                    <Legend wrapperStyle={{ fontSize: '10px' }} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Department-Wise Complaints Breakdown */}
      <div className="space-y-5">
        {visibleDepartments.map((dept) => {
          const deptTheme = getDepartmentTheme(dept.department);
          return (
            <div
              key={dept.department}
              className="glass-panel rounded-3xl border overflow-hidden transition-colors"
              style={{ borderColor: `rgba(${deptTheme.primaryRgb}, 0.35)` }}
            >
              <div
                className="p-5 border-b flex flex-col md:flex-row md:items-center justify-between gap-3"
                style={{
                  background: (isLight ? deptTheme.light : deptTheme.dark).headerGradient,
                  borderColor: `rgba(${deptTheme.primaryRgb}, 0.25)`,
                }}
              >
                <div className="flex items-center space-x-3">
                  <div
                    className="w-9 h-9 rounded-xl flex items-center justify-center shrink-0 shadow-sm"
                    style={{ backgroundColor: deptTheme.primary, color: deptTheme.onPrimary }}
                  >
                    <Building2 className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-base font-bold text-white">{dept.department}</h3>
                    <div className="flex flex-wrap gap-1.5 mt-1">
                      {(dept.by_category || []).length === 0 ? (
                        <span className="text-[11px] text-slate-400">No categories yet</span>
                      ) : (
                        dept.by_category.map((cat) => (
                          <span
                            key={cat.name}
                            className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-950/90 border text-slate-200"
                            style={{ borderColor: `rgba(${deptTheme.primaryRgb}, 0.3)` }}
                          >
                            {cat.name}: {cat.value}
                          </span>
                        ))
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                  <span
                    className="px-2.5 py-1 rounded-lg font-bold border"
                    style={{
                      backgroundColor: deptTheme.primary,
                      color: deptTheme.onPrimary,
                      borderColor: deptTheme.primary,
                    }}
                  >
                    Total: {dept.total}
                  </span>
                  {(dept.by_status || []).filter((s) => s.value > 0).map((s) => (
                    <span
                      key={s.name}
                      className="px-2 py-1 rounded-lg bg-slate-950/90 border border-slate-800 text-slate-300"
                    >
                      {s.name.replace('_', ' ')}: {s.value}
                    </span>
                  ))}
                </div>
              </div>

            {dept.complaints.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                No complaints assigned or classified under {dept.department}.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-950/60 text-slate-400 border-b border-slate-800 font-semibold">
                    <tr>
                      <th className="p-3.5">Complaint ID</th>
                      <th className="p-3.5">Title</th>
                      <th className="p-3.5">Category / Subcategory</th>
                      <th className="p-3.5">Severity / Priority</th>
                      <th className="p-3.5">Status</th>
                      <th className="p-3.5 text-right">Inspect</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {dept.complaints.map((c) => (
                      <tr key={c.complaint_id} className="hover:bg-slate-900/40 transition">
                        <td className="p-3.5 font-mono font-bold text-civic-400 whitespace-nowrap">
                          {c.complaint_id}
                        </td>
                        <td className="p-3.5 max-w-xs">
                          <div className="font-semibold text-white truncate">{c.translated_title_en || c.title}</div>
                          <div className="text-[10px] text-slate-500 truncate">{c.location?.address || 'GPS Logged'}</div>
                        </td>
                        <td className="p-3.5 whitespace-nowrap">
                          <div className="text-slate-200">{c.category || 'Unclassified'}</div>
                          <div className="text-[10px] text-slate-500">{c.subcategory || ''}</div>
                        </td>
                        <td className="p-3.5 whitespace-nowrap space-x-1">
                          <SeverityBadge severity={c.severity} />
                          <PriorityBadge priority={c.priority} />
                        </td>
                        <td className="p-3.5 whitespace-nowrap">
                          <StatusBadge status={c.status} />
                        </td>
                        <td className="p-3.5 text-right whitespace-nowrap">
                          <Link
                            to={`/admin/complaints/${c.complaint_id}`}
                            className="inline-flex items-center px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition"
                          >
                            <Eye className="w-3.5 h-3.5 mr-1" />
                            <span>View</span>
                          </Link>
                        </td>
                      </tr>
                    ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          );
        })}
      </div>
      </div>
    </div>
  );
};
