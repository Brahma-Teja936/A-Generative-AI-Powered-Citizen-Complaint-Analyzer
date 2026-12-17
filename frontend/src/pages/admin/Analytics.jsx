import React, { useState, useEffect } from 'react';
import api from '../../services/api';
import { useTheme } from '../../context/ThemeContext';
import { 
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, 
  PieChart, Pie, Cell, Legend, CartesianGrid, LabelList 
} from 'recharts';
import { BarChart3, TrendingUp, MapPin, Building2, ShieldAlert } from 'lucide-react';

const COLORS = ['#0c8fe9', '#a855f7', '#f59e0b', '#ef4444', '#10b981', '#6366f1', '#ec4899', '#14b8a6'];

export const AdminAnalytics = () => {
  const { isLight } = useTheme();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const gridStroke = isLight ? '#e2e8f0' : '#1e293b';
  const tickFill = isLight ? '#4B5563' : '#CBD5E1';
  const labelFill = isLight ? '#1F2937' : '#F9FAFB';
  const pieStroke = isLight ? '#ffffff' : '#0f172a';
  const tooltipContentStyle = {
    backgroundColor: isLight ? '#ffffff' : '#020617',
    borderColor: isLight ? '#cbd5e1' : '#334155',
    borderRadius: '12px',
    fontSize: '12px',
    color: isLight ? '#1F2937' : '#F9FAFB',
    boxShadow: isLight ? '0 10px 25px -5px rgba(15, 23, 42, 0.12)' : '0 10px 25px -5px rgba(0, 0, 0, 0.6)',
  };
  const tooltipItemStyle = { color: isLight ? '#1F2937' : '#F9FAFB' };
  const tooltipLabelStyle = { color: isLight ? '#1F2937' : '#F9FAFB', fontWeight: 700 };

  useEffect(() => {
    const fetchAnalytics = async () => {
      try {
        const res = await api.get('/admin/analytics');
        setData(res.data);
      } catch (err) {
        console.error(err);
      } finally {
        setLoading(false);
      }
    };
    fetchAnalytics();
  }, []);

  if (loading) {
    return <div className="text-center py-24 text-slate-400 text-xs">Aggregating live civic telemetry...</div>;
  }

  const breakdowns = data?.breakdowns || {};
  const summary = data?.summary || {};

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-2xl font-extrabold text-white">System Analytics & City Trends</h2>
        <p className="text-xs text-slate-400 mt-1">
          Real-time MongoDB aggregation metrics strictly derived from verified live complaints
        </p>
      </div>

      {/* Top Telemetry */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="glass-card p-5 rounded-2xl border border-slate-800">
          <div className="text-xs text-slate-400 mb-1">Total Live Complaints</div>
          <div className="text-3xl font-extrabold text-white font-mono">{summary.total || 0}</div>
        </div>
        <div className="glass-card p-5 rounded-2xl border border-slate-800">
          <div className="text-xs text-slate-400 mb-1">System Resolution Rate</div>
          <div className="text-3xl font-extrabold text-emerald-400 font-mono">{summary.resolution_rate || 0}%</div>
        </div>
        <div className="glass-card p-5 rounded-2xl border border-slate-800">
          <div className="text-xs text-slate-400 mb-1">Critical Incidents</div>
          <div className="text-3xl font-extrabold text-rose-500 font-mono">{summary.critical || 0}</div>
        </div>
        <div className="glass-card p-5 rounded-2xl border border-slate-800">
          <div className="text-xs text-slate-400 mb-1">High Priority Queue</div>
          <div className="text-3xl font-extrabold text-orange-400 font-mono">{summary.high_priority || 0}</div>
        </div>
      </div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Category Distribution */}
        <div className="glass-panel p-6 rounded-3xl border border-slate-800">
          <h3 className="text-sm font-bold text-white mb-4">Complaints by Category</h3>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={breakdowns.by_category || []} margin={{ top: 18, right: 10, left: -20, bottom: 20 }}>
                <defs>
                  <linearGradient id="catBarGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#c084fc" />
                    <stop offset="100%" stopColor="#7e22ce" />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} vertical={false} />
                <XAxis dataKey="name" stroke={tickFill} tick={{ fontSize: 10, fill: tickFill }} angle={-25} textAnchor="end" />
                <YAxis stroke={tickFill} tick={{ fontSize: 11, fill: tickFill }} allowDecimals={false} />
                <Tooltip contentStyle={tooltipContentStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} cursor={{ fill: 'rgba(192, 132, 252, 0.08)' }} />
                <Bar dataKey="value" name="Complaints" fill="url(#catBarGrad)" radius={[8, 8, 0, 0]} animationDuration={700}>
                  <LabelList dataKey="value" position="top" fill={labelFill} fontSize={11} fontWeight={700} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Priority Distribution */}
        <div className="glass-panel p-6 rounded-3xl border border-slate-800">
          <h3 className="text-sm font-bold text-white mb-4">Priority Breakdown</h3>
          <div className="h-64 w-full relative">
            <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none pb-6">
              <span className="text-2xl font-black text-white font-mono">{summary.total || 0}</span>
              <span className="text-[10px] uppercase tracking-wider text-slate-400">Cases</span>
            </div>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={breakdowns.by_priority || []}
                  cx="50%"
                  cy="48%"
                  innerRadius={52}
                  outerRadius={80}
                  paddingAngle={4}
                  stroke={pieStroke}
                  strokeWidth={2}
                  dataKey="value"
                  label
                  animationDuration={700}
                >
                  {(breakdowns.by_priority || []).map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={tooltipContentStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} />
                <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Urgency Breakdown */}
        <div className="glass-panel p-6 rounded-3xl border border-slate-800">
          <h3 className="text-sm font-bold text-white mb-4">Urgency Service-Level-Agreement (SLA) Targets</h3>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={breakdowns.by_urgency || []} margin={{ top: 18, right: 10, left: -20, bottom: 20 }}>
                <defs>
                  <linearGradient id="urgBarGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#34d399" />
                    <stop offset="100%" stopColor="#059669" />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} vertical={false} />
                <XAxis dataKey="name" stroke={tickFill} tick={{ fontSize: 10, fill: tickFill }} angle={-20} textAnchor="end" />
                <YAxis stroke={tickFill} tick={{ fontSize: 11, fill: tickFill }} allowDecimals={false} />
                <Tooltip contentStyle={tooltipContentStyle} itemStyle={tooltipItemStyle} labelStyle={tooltipLabelStyle} cursor={{ fill: 'rgba(16, 185, 129, 0.08)' }} />
                <Bar dataKey="value" name="Complaints" fill="url(#urgBarGrad)" radius={[8, 8, 0, 0]} animationDuration={700}>
                  <LabelList dataKey="value" position="top" fill={labelFill} fontSize={11} fontWeight={700} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Location Hotspots Table */}
        <div className="glass-panel p-6 rounded-3xl border border-slate-800">
          <h3 className="text-sm font-bold text-white mb-4 flex items-center space-x-2">
            <MapPin className="w-4 h-4 text-rose-400" />
            <span>Top Incident Localities & Hotspots</span>
          </h3>
          <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
            {(breakdowns.location_hotspots || []).map((h, i) => (
              <div key={i} className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 flex items-center justify-between text-xs">
                <div className="flex items-center space-x-2">
                  <span className="w-5 h-5 rounded-full bg-slate-800 flex items-center justify-center font-mono text-[10px] text-slate-400">
                    {i + 1}
                  </span>
                  <span className="font-semibold text-white">{h.area}</span>
                  <span className="text-[10px] text-slate-500">({h.city})</span>
                </div>
                <div className="font-mono font-bold text-civic-400 text-sm">
                  {h.complaints} complaints
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
