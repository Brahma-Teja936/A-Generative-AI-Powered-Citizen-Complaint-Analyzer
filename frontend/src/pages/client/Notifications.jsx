import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { Bell, Check, CheckCheck, Clock, Trash2, ArrowRight, Building2, RefreshCw } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { StatusBadge } from '../../components/ui/Badge';

const CLIENT_FILTERS = [
  { key: 'ALL', label: 'All Updates' },
  { key: 'UNREAD', label: 'Unread' },
  { key: 'COMPLAINT_UPDATE', label: 'Complaint Updates' },
  { key: 'ASSIGNMENT', label: 'Assignments' },
  { key: 'CRITICAL_ALERT', label: 'Critical Alerts' },
];

export const ClientNotifications = () => {
  const navigate = useNavigate();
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
      const res = await api.get(`/client/notifications?${params.toString()}`);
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
    const timer = setInterval(fetchNotifs, 8000);
    window.addEventListener('focus', fetchNotifs);
    return () => {
      clearInterval(timer);
      window.removeEventListener('focus', fetchNotifs);
    };
  }, [filter, page]);

  const markRead = async (id, e) => {
    if (e) e.stopPropagation();
    try {
      await api.put(`/client/notifications/${id}/read`);
      setNotifications((prev) =>
        prev.map((n) => (n.id === id || n._id === id ? { ...n, is_read: true } : n))
      );
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch (err) {
      console.error(err);
    }
  };

  const markAllRead = async () => {
    setMarkingAll(true);
    try {
      await api.put('/client/notifications/read-all');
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
      await api.delete(`/client/notifications/${id}`);
      setNotifications((prev) => {
        const target = prev.find((n) => n.id === id || n._id === id);
        if (target && !target.is_read) {
          setUnreadCount((c) => Math.max(0, c - 1));
        }
        return prev.filter((n) => n.id !== id && n._id !== id);
      });
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to delete notification');
    }
  };

  const clearAllNotifications = async () => {
    if (!window.confirm('Are you sure you want to clear all notifications?')) {
      return;
    }
    setClearing(true);
    try {
      await api.delete('/client/notifications');
      setNotifications([]);
      setUnreadCount(0);
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to clear notifications');
    } finally {
      setClearing(false);
    }
  };

  const openNotification = async (n) => {
    const notifId = n.id || n._id;
    if (!n.is_read) {
      await markRead(notifId);
    }
    const targetLink = n.link || (n.complaint_id ? `/client/complaints/${n.complaint_id}` : null);
    if (targetLink) {
      navigate(targetLink);
    }
  };

  const visibleNotifs = notifications;

  return (
    <div className="max-w-4xl mx-auto space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center space-x-2.5">
          <Bell className="w-5 h-5 text-civic-400" />
          <div>
            <h2 className="text-xl font-bold text-white flex items-center gap-2">
              <span>Complaint Status Notifications</span>
              {unreadCount > 0 && (
                <span className="px-2 py-0.5 text-[11px] font-bold rounded-full bg-rose-600 text-white">
                  {unreadCount} Unread
                </span>
              )}
            </h2>
            <p className="text-xs text-slate-400">
              Live status updates and officer work progress across all municipal departments
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="secondary" size="sm" onClick={fetchNotifs} title="Refresh notifications">
            <RefreshCw className="w-3.5 h-3.5" />
          </Button>
          {unreadCount > 0 && (
            <Button
              type="button"
              variant="primary"
              size="sm"
              onClick={markAllRead}
              loading={markingAll}
            >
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
              className="text-rose-400 hover:text-rose-300 border-rose-900/50 hover:bg-rose-950/40"
            >
              <Trash2 className="w-3.5 h-3.5 mr-1.5" />
              <span>{clearing ? 'Clearing...' : 'Clear All'}</span>
            </Button>
          )}
        </div>
      </div>

      {/* Filter Tabs */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {CLIENT_FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            onClick={() => {
              setPage(1);
              setFilter(f.key);
            }}
            className={`px-3 py-1.5 rounded-xl font-semibold border transition ${
              filter === f.key
                ? 'bg-civic-600 text-white border-civic-500'
                : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
            }`}
          >
            {f.label}
            {f.key === 'UNREAD' ? ` (${unreadCount})` : ''}
          </button>
        ))}
      </div>

      <div className="glass-panel rounded-2xl border border-slate-800 divide-y divide-slate-800 overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-xs text-slate-400">Loading notifications...</div>
        ) : visibleNotifs.length === 0 ? (
          <div className="p-10 text-center text-xs text-slate-400">
            {filter === 'UNREAD' ? 'All notifications have been read.' : 'No notifications found.'}
          </div>
        ) : (
          visibleNotifs.map((n) => {
            const notifId = n.id || n._id;
            const hasStructuredStatus = Boolean(n.previous_status || n.new_status);
            return (
              <div
                key={notifId}
                onClick={() => openNotification(n)}
                className={`p-4 sm:p-5 flex items-start justify-between gap-3 text-xs transition cursor-pointer ${
                  n.is_read
                    ? 'opacity-80 hover:opacity-100 hover:bg-slate-900/40'
                    : 'bg-civic-950/20 hover:bg-civic-950/35 border-l-4 border-l-civic-500'
                }`}
              >
                <div className="space-y-2 flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {!n.is_read && <span className="w-2 h-2 rounded-full bg-civic-400 shrink-0" />}
                    <span className="font-bold text-sm text-white">{n.title}</span>
                    {n.complaint_id && (
                      <span className="font-mono text-[11px] font-semibold px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-civic-400">
                        {n.complaint_id}
                      </span>
                    )}
                    {n.department_name && (
                      <span className="inline-flex items-center gap-1 text-[11px] text-slate-300">
                        <Building2 className="w-3 h-3 text-slate-400" />
                        <span>{n.department_name}</span>
                      </span>
                    )}
                  </div>

                  {n.complaint_title && (
                    <div className="text-xs font-medium text-slate-200">
                      {n.complaint_title}
                    </div>
                  )}

                  {hasStructuredStatus ? (
                    <div className="flex flex-wrap items-center gap-2 pt-0.5">
                      {n.previous_status && (
                        <>
                          <span className="text-[11px] text-slate-400">Previous:</span>
                          <StatusBadge status={n.previous_status} />
                          <ArrowRight className="w-3.5 h-3.5 text-slate-500" />
                        </>
                      )}
                      {n.new_status && (
                        <>
                          <span className="text-[11px] text-slate-400">Current:</span>
                          <StatusBadge status={n.new_status} />
                        </>
                      )}
                    </div>
                  ) : (
                    <div className="text-slate-300 leading-relaxed whitespace-pre-line">{n.message}</div>
                  )}

                  {n.remarks && (
                    <div className="p-2.5 rounded-xl bg-slate-900/70 border border-slate-800 text-slate-200 leading-relaxed">
                      <span className="font-semibold text-civic-400">Work Progress: </span>
                      <span>{n.remarks}</span>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                    <div className="text-[10px] text-slate-400 flex items-center space-x-1">
                      <Clock className="w-3 h-3" />
                      <span>{new Date(n.created_at).toLocaleString()}</span>
                    </div>
                    {(n.link || n.complaint_id) && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-civic-400">
                        <span>View Complaint Timeline</span>
                        <ArrowRight className="w-3 h-3" />
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex items-center space-x-1.5 shrink-0 pt-0.5">
                  {!n.is_read && (
                    <button
                      type="button"
                      onClick={(e) => markRead(notifId, e)}
                      title="Mark as read"
                      className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white transition"
                    >
                      <Check className="w-3.5 h-3.5" />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={(e) => deleteNotification(notifId, e)}
                    title="Delete notification"
                    className="p-1.5 rounded-lg bg-slate-800/60 hover:bg-rose-950/80 hover:text-rose-400 text-slate-400 border border-slate-700 transition"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <div className="flex justify-center gap-2 text-xs pt-2">
        <button
          type="button"
          disabled={page <= 1}
          onClick={() => setPage((p) => Math.max(1, p - 1))}
          className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300 disabled:opacity-40"
        >
          Previous
        </button>
        <span className="px-3 py-1.5 font-mono text-slate-400">Page {page}</span>
        <button
          type="button"
          disabled={visibleNotifs.length < 30}
          onClick={() => setPage((p) => p + 1)}
          className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300 disabled:opacity-40"
        >
          Next
        </button>
      </div>
    </div>
  );
};
