import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { Bell, Check, CheckCheck, Clock, Trash2, ArrowRight, RefreshCw } from 'lucide-react';
import { Button } from '../../components/ui/Button';

const CATEGORIES = [
  { key: 'ALL', label: 'All' },
  { key: 'UNREAD', label: 'Unread' },
  { key: 'COMPLAINT_UPDATE', label: 'Complaint Updates' },
  { key: 'ASSIGNMENT', label: 'Assignments' },
  { key: 'CRITICAL_ALERT', label: 'Critical Alerts' },
  { key: 'ADMINISTRATIVE', label: 'Administrative' },
];

export const AdminNotifications = () => {
  const navigate = useNavigate();
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [filter, setFilter] = useState('ALL');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [markingAll, setMarkingAll] = useState(false);

  const fetchNotifs = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ page: String(page), page_size: '30' });
      if (filter === 'UNREAD') params.set('unread_only', 'true');
      else if (filter !== 'ALL') params.set('category', filter);
      const res = await api.get(`/admin/notifications?${params.toString()}`);
      setNotifications(res.data?.notifications || []);
      setUnreadCount(res.data?.unread_count ?? 0);
    } catch (e) {
      console.error(e);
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
      await api.put(`/admin/notifications/${id}/read`);
      setNotifications((prev) => prev.map((n) => ((n.id || n._id) === id ? { ...n, is_read: true } : n)));
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch (err) {
      console.error(err);
    }
  };

  const markAllRead = async () => {
    setMarkingAll(true);
    try {
      await api.put('/admin/notifications/read-all');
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
      await api.delete(`/admin/notifications/${id}`);
      setNotifications((prev) => prev.filter((n) => (n.id || n._id) !== id));
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to delete notification');
    }
  };

  const openNotification = async (n) => {
    const nid = n.id || n._id;
    if (!n.is_read) await markRead(nid);
    if (n.link) navigate(n.link);
    else if (n.complaint_id) navigate(`/admin/complaints/${n.complaint_id}`);
  };

  return (
    <div className="max-w-5xl mx-auto space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Bell className="w-5 h-5 text-civic-400" />
          <div>
            <h2 className="text-xl font-bold text-white flex items-center gap-2">
              <span>Command Center Notifications</span>
              {unreadCount > 0 && (
                <span className="px-2 py-0.5 text-[11px] font-bold rounded-full bg-rose-600 text-white">
                  {unreadCount} Unread
                </span>
              )}
            </h2>
            <p className="text-xs text-slate-400">
              Real-time alerts for complaints, critical escalations, handovers, and officer account events
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button type="button" variant="secondary" size="sm" onClick={fetchNotifs}>
            <RefreshCw className="w-3.5 h-3.5" />
          </Button>
          {unreadCount > 0 && (
            <Button type="button" variant="primary" size="sm" onClick={markAllRead} loading={markingAll}>
              <CheckCheck className="w-3.5 h-3.5 mr-1.5" />
              <span>Mark All Read</span>
            </Button>
          )}
        </div>
      </div>

      <div className="flex flex-wrap gap-2 text-xs">
        {CATEGORIES.map((c) => (
          <button
            key={c.key}
            type="button"
            onClick={() => {
              setPage(1);
              setFilter(c.key);
            }}
            className={`px-3 py-1.5 rounded-xl font-semibold border transition ${
              filter === c.key
                ? 'bg-civic-600 text-white border-civic-500'
                : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
            }`}
          >
            {c.label}
          </button>
        ))}
      </div>

      <div className="glass-panel rounded-2xl border border-slate-800 divide-y divide-slate-800 overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-xs text-slate-400">Loading notifications...</div>
        ) : notifications.length === 0 ? (
          <div className="p-10 text-center text-xs text-slate-400">No notifications found for this filter.</div>
        ) : (
          notifications.map((n) => {
            const nid = n.id || n._id;
            return (
              <div
                key={nid}
                onClick={() => openNotification(n)}
                className={`p-4 flex items-start justify-between gap-3 text-xs transition cursor-pointer ${
                  n.is_read
                    ? 'opacity-80 hover:opacity-100 hover:bg-slate-900/40'
                    : 'bg-civic-950/20 hover:bg-civic-950/35 border-l-4 border-l-civic-500'
                }`}
              >
                <div className="space-y-1.5 flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {!n.is_read && <span className="w-2 h-2 rounded-full bg-civic-400 shrink-0" />}
                    <span className="font-bold text-sm text-white">{n.title}</span>
                    {n.complaint_id && (
                      <span className="font-mono text-[11px] font-semibold px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-civic-400">
                        {n.complaint_id}
                      </span>
                    )}
                    {n.category && (
                      <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-slate-800 text-slate-300">
                        {n.category}
                      </span>
                    )}
                  </div>
                  <div className="text-slate-300 leading-relaxed whitespace-pre-line">{n.message}</div>
                  <div className="flex items-center justify-between pt-1 text-[10px] text-slate-400">
                    <span className="flex items-center gap-1">
                      <Clock className="w-3 h-3" />
                      <span>{new Date(n.created_at).toLocaleString()}</span>
                    </span>
                    {(n.link || n.complaint_id) && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-civic-400">
                        <span>Open Details</span>
                        <ArrowRight className="w-3 h-3" />
                      </span>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {!n.is_read && (
                    <button
                      type="button"
                      onClick={(e) => markRead(nid, e)}
                      title="Mark as read"
                      className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white"
                    >
                      <Check className="w-3.5 h-3.5" />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={(e) => deleteNotification(nid, e)}
                    title="Delete notification"
                    className="p-1.5 rounded-lg bg-slate-800/60 hover:bg-rose-950/80 text-slate-400 hover:text-rose-400 border border-slate-700"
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
          className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300 disabled:opacity-40"
        >
          Previous
        </button>
        <span className="px-3 py-1.5 font-mono text-slate-400">Page {page}</span>
        <button
          type="button"
          disabled={notifications.length < 30}
          onClick={() => setPage((p) => p + 1)}
          className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300 disabled:opacity-40"
        >
          Next
        </button>
      </div>
    </div>
  );
};
