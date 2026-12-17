import React, { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { Bell, Check, CheckCheck, Clock, ArrowRight } from 'lucide-react';

export const NotificationBell = ({ apiBase = '/client', allPagePath = '/client/notifications' }) => {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const panelRef = useRef(null);

  const fetchPreview = async () => {
    try {
      const res = await api.get(`${apiBase}/notifications?page=1&page_size=8`);
      const list = res.data?.notifications || [];
      setItems(list.slice(0, 8));
      setUnreadCount(
        res.data?.unread_count ?? list.filter((n) => !n.is_read).length
      );
    } catch {
      // ignore transient errors
    }
  };

  useEffect(() => {
    fetchPreview();
    const timer = setInterval(fetchPreview, 12000);
    return () => clearInterval(timer);
  }, [apiBase]);

  useEffect(() => {
    const handleOutside = (e) => {
      if (panelRef.current && !panelRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    if (open) document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, [open]);

  const handleMarkRead = async (n, e) => {
    e.stopPropagation();
    const nid = n.id || n._id;
    try {
      await api.put(`${apiBase}/notifications/${nid}/read`);
      setItems((prev) => prev.map((x) => ((x.id || x._id) === nid ? { ...x, is_read: true } : x)));
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch {
      // ignore
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await api.put(`${apiBase}/notifications/read-all`);
      setItems((prev) => prev.map((x) => ({ ...x, is_read: true })));
      setUnreadCount(0);
    } catch {
      // ignore
    }
  };

  const handleItemClick = async (n) => {
    const nid = n.id || n._id;
    if (!n.is_read) {
      try {
        await api.put(`${apiBase}/notifications/${nid}/read`);
        setUnreadCount((c) => Math.max(0, c - 1));
      } catch {
        // ignore
      }
    }
    setOpen(false);
    if (n.link) {
      navigate(n.link);
    } else {
      navigate(allPagePath);
    }
  };

  return (
    <div className="relative" ref={panelRef}>
      <button
        type="button"
        onClick={() => {
          setOpen((v) => !v);
          if (!open) fetchPreview();
        }}
        title="Notifications"
        className="relative p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800/70 transition"
      >
        <Bell className="w-4 h-4" />
        {unreadCount > 0 && (
          <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-rose-600 text-white text-[10px] font-bold flex items-center justify-center">
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-80 sm:w-96 max-h-[75vh] flex flex-col glass-panel rounded-2xl border border-slate-800 shadow-2xl z-50 overflow-hidden bg-slate-900">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between text-xs">
            <span className="font-bold text-white">Notifications ({unreadCount} unread)</span>
            {unreadCount > 0 && (
              <button
                type="button"
                onClick={handleMarkAllRead}
                className="inline-flex items-center gap-1 text-[11px] text-civic-400 hover:text-civic-300 font-semibold"
              >
                <CheckCheck className="w-3.5 h-3.5" />
                <span>Mark all read</span>
              </button>
            )}
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-slate-800/70">
            {items.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-400">No notifications yet.</div>
            ) : (
              items.map((n) => {
                const nid = n.id || n._id;
                return (
                  <div
                    key={nid}
                    onClick={() => handleItemClick(n)}
                    className={`p-3 text-xs cursor-pointer transition flex items-start justify-between gap-2 ${
                      n.is_read ? 'opacity-75 hover:bg-slate-800/40' : 'bg-civic-950/25 hover:bg-civic-950/40'
                    }`}
                  >
                    <div className="space-y-1 min-w-0 flex-1">
                      <div className="flex items-center gap-1.5 font-semibold text-white">
                        {!n.is_read && <span className="w-2 h-2 rounded-full bg-civic-400 shrink-0" />}
                        <span className="truncate">{n.title}</span>
                      </div>
                      <p className="text-[11px] text-slate-300 line-clamp-2 whitespace-pre-line">{n.message}</p>
                      <div className="text-[10px] text-slate-500 flex items-center gap-1">
                        <Clock className="w-3 h-3" />
                        <span>{new Date(n.created_at).toLocaleString()}</span>
                      </div>
                    </div>
                    {!n.is_read && (
                      <button
                        type="button"
                        onClick={(e) => handleMarkRead(n, e)}
                        title="Mark as read"
                        className="p-1 rounded bg-slate-800 text-slate-300 hover:text-white shrink-0"
                      >
                        <Check className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                );
              })
            )}
          </div>

          <button
            type="button"
            onClick={() => {
              setOpen(false);
              navigate(allPagePath);
            }}
            className="px-4 py-2.5 border-t border-slate-800 text-xs font-semibold text-civic-400 hover:bg-slate-800/60 flex items-center justify-center gap-1.5"
          >
            <span>View All Notifications</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </div>
  );
};
