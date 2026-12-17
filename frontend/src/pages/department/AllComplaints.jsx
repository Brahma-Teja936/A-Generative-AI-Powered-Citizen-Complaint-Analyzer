import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { StatusBadge, SeverityBadge, UrgencyBadge } from '../../components/ui/Badge';
import { Button } from '../../components/ui/Button';
import { Search, Download, ArrowRight, Layers, RefreshCw } from 'lucide-react';

export const DepartmentAllComplaints = () => {
  const { theme, palette, isLight } = useDepartmentTheme();
  const [complaints, setComplaints] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('ALL');
  const [severity, setSeverity] = useState('ALL');
  const [priority, setPriority] = useState('ALL');
  const [sortBy, setSortBy] = useState('created_at');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalItems, setTotalItems] = useState(0);

  const fetchAll = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({
        page: String(page),
        page_size: '20',
        status,
        severity,
        priority,
        sort: sortBy,
        search: search.trim(),
      });
      const res = await api.get(`/department/all-complaints?${params.toString()}`);
      setComplaints(res.data.items || []);
      setTotalPages(res.data.pages || 1);
      setTotalItems(res.data.total || 0);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchAll();
  }, [page, status, severity, priority, sortBy]);

  const handleSearch = (e) => {
    e.preventDefault();
    setPage(1);
    fetchAll();
  };

  const exportCsv = () => {
    const header = ['Complaint ID', 'Department', 'Title', 'Status', 'Severity', 'Priority', 'Category', 'Address', 'Created At'];
    const rows = complaints.map((c) => [
      c.complaint_id,
      c.department || theme.name,
      (c.translated_title_en || c.title || '').replace(/"/g, '""'),
      c.status,
      c.severity,
      c.priority,
      c.subcategory || c.category || '',
      (c.location?.address || '').replace(/"/g, '""'),
      c.created_at || '',
    ]);
    const csv = [header.join(','), ...rows.map((r) => r.map((v) => `"${v}"`).join(','))].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${theme.id}-complaints-p${page}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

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
            <Layers className="w-5 h-5" style={{ color: theme.accent }} />
            <span>All Complaints ({totalItems})</span>
          </h2>
          <p className="text-xs mt-1" style={{ color: palette.textSecondary }}>
            Complete searchable archive and active queue assigned strictly to {theme.name}
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <Button type="button" variant="secondary" size="sm" onClick={exportCsv} disabled={complaints.length === 0}>
            <Download className="w-3.5 h-3.5 mr-1.5" />
            <span>Export CSV</span>
          </Button>
          <Button type="button" variant="secondary" size="sm" onClick={fetchAll}>
            <RefreshCw className="w-3.5 h-3.5" />
          </Button>
        </div>
      </div>

      {/* Search & Department-Scoped Filters */}
      <div className="dept-panel rounded-2xl p-4 space-y-3 text-xs">
        <form onSubmit={handleSearch} className="flex flex-col sm:flex-row gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 absolute left-3 top-2.5" style={{ color: palette.textMuted }} />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={`Search ${theme.name} complaint ID, title, category, or address...`}
              className="dept-input w-full pl-9 pr-4 py-2 rounded-xl outline-none text-xs"
            />
          </div>
          <Button type="submit" variant="department" size="sm">
            Search
          </Button>
        </form>

        <div className="flex flex-wrap items-center gap-2 pt-1 border-t" style={{ borderColor: palette.border }}>
          {['ALL', 'ASSIGNED', 'ACCEPTED', 'IN_PROGRESS', 'ON_HOLD', 'RESOLVED', 'REJECTED', 'REOPENED', 'CLOSED'].map((st) => {
            const active = status === st;
            return (
              <button
                key={st}
                type="button"
                onClick={() => {
                  setStatus(st);
                  setPage(1);
                }}
                className="px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition"
                style={
                  active
                    ? { backgroundColor: theme.primary, color: theme.onPrimary, borderColor: theme.primary }
                    : { backgroundColor: palette.surfaceBg, color: palette.textSecondary, borderColor: palette.border }
                }
              >
                {st.replace('_', ' ')}
              </button>
            );
          })}

          <div className="flex flex-wrap items-center gap-2 ml-auto">
            <select
              value={severity}
              onChange={(e) => {
                setSeverity(e.target.value);
                setPage(1);
              }}
              className="dept-input rounded-lg px-2.5 py-1.5 text-xs outline-none"
            >
              <option value="ALL">All Severities</option>
              <option value="CRITICAL">Critical</option>
              <option value="HIGH">High</option>
              <option value="MEDIUM">Medium</option>
              <option value="LOW">Low</option>
            </select>
            <select
              value={priority}
              onChange={(e) => {
                setPriority(e.target.value);
                setPage(1);
              }}
              className="dept-input rounded-lg px-2.5 py-1.5 text-xs outline-none"
            >
              <option value="ALL">All Priorities</option>
              <option value="CRITICAL">Critical</option>
              <option value="VERY HIGH">Very High</option>
              <option value="HIGH">High</option>
              <option value="MEDIUM">Medium</option>
              <option value="LOW">Low</option>
            </select>
            <select
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(1);
              }}
              className="dept-input rounded-lg px-2.5 py-1.5 text-xs outline-none"
            >
              <option value="created_at">Sort: Newest Filed</option>
              <option value="updated_at">Sort: Recently Updated</option>
            </select>
          </div>
        </div>
      </div>

      {/* Table */}
      <div className="dept-panel rounded-2xl overflow-hidden">
        {loading ? (
          <div className="py-16 text-center text-xs" style={{ color: palette.textMuted }}>
            Loading complaints assigned to {theme.name}...
          </div>
        ) : complaints.length === 0 ? (
          <div className="py-16 text-center text-xs" style={{ color: palette.textMuted }}>
            No complaints assigned to {theme.name} matching these filters.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead
                className="border-b font-semibold"
                style={{ backgroundColor: palette.subtleBg, borderColor: palette.border, color: palette.textSecondary }}
              >
                <tr>
                  <th className="p-3.5">ID</th>
                  <th className="p-3.5">Department</th>
                  <th className="p-3.5">Complaint</th>
                  <th className="p-3.5">Category / Location</th>
                  <th className="p-3.5">Severity / Urgency</th>
                  <th className="p-3.5">Status</th>
                  <th className="p-3.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: palette.border }}>
                {complaints.map((c) => (
                  <tr
                    key={c.complaint_id}
                    className="transition"
                    style={{ borderColor: palette.border }}
                    onMouseEnter={(e) => { e.currentTarget.style.backgroundColor = palette.subtleBg; }}
                    onMouseLeave={(e) => { e.currentTarget.style.backgroundColor = 'transparent'; }}
                  >
                    <td className="p-3.5 font-mono font-bold whitespace-nowrap" style={{ color: theme.accent }}>
                      <div>{c.complaint_id}</div>
                      {c.auto_routed && (
                        <span
                          className="inline-block mt-1 text-[9px] font-mono font-bold uppercase px-1.5 py-0.5 rounded border"
                          style={{
                            backgroundColor: palette.badgeBg,
                            color: palette.badgeText,
                            borderColor: `rgba(${theme.primaryRgb}, 0.45)`,
                          }}
                        >
                          AI Auto-Routed
                        </span>
                      )}
                    </td>
                    <td className="p-3.5 whitespace-nowrap">
                      <span
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-semibold"
                        style={{
                          backgroundColor: isLight ? theme.light.badgeBg : theme.dark.badgeBg,
                          color: isLight ? theme.light.badgeText : theme.dark.badgeText,
                          borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
                        }}
                      >
                        <span
                          className="w-2 h-2 rounded-full shrink-0"
                          style={{ backgroundColor: theme.primary }}
                        />
                        <span>{c.department || theme.name}</span>
                      </span>
                    </td>
                    <td className="p-3.5 max-w-sm">
                      <div className="font-semibold truncate" style={{ color: palette.textPrimary }}>
                        {c.translated_title_en || c.title}
                      </div>
                      <div className="text-[11px] line-clamp-1" style={{ color: palette.textSecondary }}>
                        {c.translated_text_en || c.original_text}
                      </div>
                    </td>
                    <td className="p-3.5 whitespace-nowrap">
                      <div style={{ color: palette.textPrimary }}>{c.subcategory || c.category || 'General'}</div>
                      <div className="text-[10px]" style={{ color: palette.textMuted }}>
                        {c.location?.area || c.location?.address || 'GPS Logged'}
                      </div>
                    </td>
                    <td className="p-3.5 whitespace-nowrap">
                      <div className="flex items-center gap-1.5">
                        <SeverityBadge severity={c.severity} />
                        <UrgencyBadge urgency={c.urgency} />
                      </div>
                    </td>
                    <td className="p-3.5 whitespace-nowrap">
                      <StatusBadge status={c.status} />
                    </td>
                    <td className="p-3.5 text-right whitespace-nowrap">
                      <Link to={`/department/complaints/${c.complaint_id}`}>
                        <Button variant="department" size="sm">
                          <span>Manage</span>
                          <ArrowRight className="w-3 h-3 ml-1" />
                        </Button>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {totalPages > 1 && (
        <div className="flex justify-center items-center gap-2 text-xs">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          <span className="px-3 py-1 font-mono" style={{ color: palette.textMuted }}>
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
