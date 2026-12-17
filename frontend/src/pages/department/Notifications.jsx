import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { useDepartmentTheme } from '../../context/DepartmentThemeContext';
import { Bell, Check, CheckCheck, Clock, Trash2, ArrowRight, RefreshCw } from 'lucide-react';
import { Button } from '../../components/ui/Button';

const DEPT_FILTERS = [
  { key: 'ALL', label: 'All' },
  { key: 'UNREAD', label: 'Unread' },
  { key: 'ASSIGNMENT', label: 'Assignments' },
  { key: 'COMPLAINT_UPDATE', label: 'Complaint Updates' },
  { key: 'CRITICAL_ALERT', label: 'Critical Alerts' },
  { key: 'ADMINISTRATIVE', label: 'Administrative' },
];

export const DepartmentNotifications = () => {
  const navigate = useNavigate();
  const { theme, palette } = useDepartmentTheme();
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [filter, setFilter] = useState('ALL');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [clearing, setClearing] = useState(false);
  const [markingAll, setMarkingAll] = useState(false);

  const fetchNotifs = async () => {
    try {
      const params = new URLSearchParams({ page: String(page), page_size: '30' });
      if (filter === 'UNREAD') params.set('unread_only', 'true');
      else if (filter !== 'ALL') params.set('category', filter);
      const res = await api.get(`/department/notifications?${params.toString()}`);
      const list = res.data.notifications || [];
      setNotifications(list);
      setUnreadCount(res.data.unread_count ?? list.filter((n) => !n.is_read).length);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchNotifs();
  }, [filter, page]);

  const markRead = async (id, e) => {
    if (e) e.stopPropagation();
    try {
      await api.put(`/department/notifications/${id}/read`);
      setNotifications((prev) => prev.map((n) => (n.id === id || n._id === id ? { ...n, is_read: true } : n)));
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch (e) {
      console.error(e);
    }
  };

  const markAllRead = async () => {
    setMarkingAll(true);
    try {
      await api.put('/department/notifications/read-all');
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      setUnreadCount(0);
    } catch (err) {
      console.error(err);
    } finally {
      setMarkingAll(false);
    }
  };

  const deleteNotification = async (id, e) => {
    if (e) e.stopPropagation();
    try {
      await api.delete(`/department/notifications/${id}`);
      setNotifications((prev) => prev.filter((n) => n.id !== id && n._id !== id));
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to delete notification');
    }
  };

  const clearAllNotifications = async () => {
    if (!window.confirm('Are you sure you want to clear all department notifications?')) {
      return;
    }
    setClearing(true);
    try {
      await api.delete('/department/notifications');
      setNotifications([]);
      setUnreadCount(0);
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to clear notifications');
    } finally {
      setClearing(false);
    }
  };

  const openNotification = async (n) => {
    const nid = n.id || n._id;
    if (!n.is_read) await markRead(nid);
    if (n.link) navigate(n.link);
    else if (n.complaint_id) navigate(`/department/complaints/${n.complaint_id}`);
  };

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      <div className="dept-header-banner rounded-3xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center space-x-3">
          <div
            className="w-10 h-10 rounded-xl flex items-center justify-center shrink-0"
            style={{ backgroundColor: theme.primary, color: theme.onPrimary }}
          >
            <Bell className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-xl font-bold flex items-center gap-2" style={{ color: palette.textPrimary }}>
              <span>Department Notifications</span>
              {unreadCount > 0 && (
                <span className="px-2 py-0.5 text-[11px] font-bold rounded-full bg-rose-600 text-white">
                  {unreadCount} Unread
                </span>
              )}
            </h2>
            <p className="text-xs" style={{ color: palette.textSecondary }}>
              Dispatch alerts and status updates for {theme.name}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="secondary" size="sm" onClick={fetchNotifs}>
            <RefreshCw className="w-3.5 h-3.5" />
          </Button>
          {unreadCount > 0 && (
            <Button type="button" variant="department" size="sm" onClick={markAllRead} loading={markingAll}>
              <CheckCheck className="w-3.5 h-3.5 mr-1.5" />
              <span>Mark All Read</span>
            </Button>
          )}
          {notifications.length > 0 && (
            <Button
              variant="secondary"
              size="sm"
              onClick={clearAllNotifications}
              disabled={clearing}
              className="text-rose-500 border-rose-500/30 hover:bg-rose-500/10"
            >
              <Trash2 className="w-3.5 h-3.5 mr-1.5" />
              <span>{clearing ? 'Clearing...' : 'Clear All'}</span>
            </Button>
          )}
        </div>
      </div>

      <div className="flex flex-wrap gap-2 text-xs">
        {DEPT_FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            onClick={() => {
              setPage(1);
              setFilter(f.key);
            }}
            className="px-3 py-1.5 rounded-xl font-semibold border transition"
            style={
              filter === f.key
                ? { backgroundColor: theme.primary, color: theme.onPrimary, borderColor: theme.primary }
                : { backgroundColor: palette.surfaceBg, color: palette.textSecondary, borderColor: palette.border }
            }
          >
            {f.label}
            {f.key === 'UNREAD' ? ` (${unreadCount})` : ''}
          </button>
        ))}
      </div>

      <div className="dept-panel rounded-2xl divide-y overflow-hidden" style={{ borderColor: palette.border }}>
        {loading ? (
          <div className="p-8 text-center text-xs" style={{ color: palette.textMuted }}>
            Loading department updates...
          </div>
        ) : notifications.length === 0 ? (
          <div className="p-8 text-center text-xs" style={{ color: palette.textMuted }}>
            No notifications found.
          </div>
        ) : (
          notifications.map((n) => {
            const notifId = n.id || n._id;
            return (
              <div
                key={notifId}
                onClick={() => openNotification(n)}
                className={`p-4 flex items-start justify-between gap-3 text-xs transition cursor-pointer ${
                  n.is_read ? 'opacity-80 hover:opacity-100' : ''
                }`}
                style={{
                  backgroundColor: n.is_read ? 'transparent' : palette.subtleBg,
                  borderColor: palette.border,
                }}
              >
                <div className="space-y-1 flex-1 pr-2">
                  <div className="font-semibold flex flex-wrap items-center gap-2" style={{ color: palette.textPrimary }}>
                    {!n.is_read && (
                      <span
                        className="w-2 h-2 rounded-full shrink-0"
                        style={{ backgroundColor: theme.primary }}
                      />
                    )}
                    <span>{n.title}</span>
                    {n.complaint_id && (
                      <span
                        className="font-mono text-[10px] px-2 py-0.5 rounded border"
                        style={{ backgroundColor: palette.badgeBg, color: palette.badgeText, borderColor: palette.border }}
                      >
                        {n.complaint_id}
                      </span>
                    )}
                  </div>
                  <div className="leading-relaxed whitespace-pre-line" style={{ color: palette.textSecondary }}>
                    {n.message}
                  </div>
                  <div
                    className="text-[10px] flex items-center justify-between pt-1"
                    style={{ color: palette.textMuted }}
                  >
                    <span className="flex items-center space-x-1">
                      <Clock className="w-3 h-3" />
                      <span>{new Date(n.created_at).toLocaleString()}</span>
                    </span>
                    {(n.link || n.complaint_id) && (
                      <span className="inline-flex items-center gap-1 font-semibold" style={{ color: theme.primary }}>
                        <span>Open Complaint</span>
                        <ArrowRight className="w-3 h-3" />
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex items-center space-x-1.5 shrink-0 pt-0.5">
                  {!n.is_read && (
                    <button
                      onClick={(e) => markRead(notifId, e)}
                      title="Mark as read"
                      className="p-1.5 rounded-lg border transition"
                      style={{
                        backgroundColor: palette.badgeBg,
                        borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
                        color: palette.badgeText,
                      }}
                    >
                      <Check className="w-3.5 h-3.5" />
                    </button>
                  )}
                  <button
                    onClick={(e) => deleteNotification(notifId, e)}
                    title="Delete notification"
                    className="p-1.5 rounded-lg border text-rose-500 hover:bg-rose-500/10 transition"
                    style={{ borderColor: palette.border }}
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <div className="flex justify-center gap-2 text-xs">
        <button
          type="button"
          disabled={page <= 1}
          onClick={() => setPage((p) => Math.max(1, p - 1))}
          className="px-3 py-1.5 rounded-lg border disabled:opacity-40"
          style={{ borderColor: palette.border, color: palette.textSecondary }}
        >
          Previous
        </button>
        <span className="px-3 py-1.5 font-mono" style={{ color: palette.textMuted }}>
          Page {page}
        </span>
        <button
          type="button"
          disabled={notifications.length < 30}
          onClick={() => setPage((p) => p + 1)}
          className="px-3 py-1.5 rounded-lg border disabled:opacity-40"
          style={{ borderColor: palette.border, color: palette.textSecondary }}
        >
          Next
        </button>
      </div>
    </div>
  );
};
