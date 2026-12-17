import React, { useState, useEffect } from 'react';
import { Outlet, Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import api from '../services/api';
import { DepartmentThemeProvider, useDepartmentTheme } from '../context/DepartmentThemeContext';
import { DepartmentWatermark } from '../components/ui/DepartmentWatermark';
import { NotificationBell } from '../components/ui/NotificationBell';
import {
  Building2,
  LayoutDashboard,
  ClipboardList,
  GitMerge,
  AlertOctagon,
  Layers,
  Wrench,
  Bell,
  User,
  BarChart3,
  Settings,
  LogOut,
  Menu,
  X,
  Sun,
  Moon,
} from 'lucide-react';

const DepartmentLayoutShell = () => {
  const { user, logout } = useAuth();
  const { theme, palette, isLight, colorMode, toggleColorMode, cssVars } = useDepartmentTheme();
  const location = useLocation();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [sharedCount, setSharedCount] = useState(0);
  const [criticalQueueCount, setCriticalQueueCount] = useState(0);

  const departmentName = user?.department_name || user?.name || theme.name;
  const departmentEmail = user?.department_email || user?.email || '';

  useEffect(() => {
    let active = true;
    const fetchUnread = async () => {
      try {
        const [notifRes, dashRes] = await Promise.all([
          api.get('/department/notifications'),
          api.get('/department/dashboard?days=7').catch(() => ({ data: { stats: {} } })),
        ]);
        if (!active) return;
        const list = notifRes.data?.notifications || [];
        setUnreadCount(list.filter((n) => !n.is_read).length);
        setSharedCount(dashRes.data?.stats?.shared_count || 0);
        setCriticalQueueCount(dashRes.data?.stats?.critical_queue_count || 0);
      } catch {
        // Ignore transient polling failures
      }
    };
    fetchUnread();
    const timer = setInterval(fetchUnread, 25000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [location.pathname]);

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const navItems = [
    { label: 'Workstation Dashboard', path: '/department/dashboard', icon: LayoutDashboard },
    { label: 'Assigned Complaints', path: '/department/complaints', icon: ClipboardList },
    {
      label: 'Shared Complaints',
      path: '/department/shared-complaints',
      icon: GitMerge,
      badge: sharedCount > 0 ? sharedCount : null,
    },
    {
      label: 'Critical Complaints',
      path: '/department/critical-complaints',
      icon: AlertOctagon,
      badge: criticalQueueCount > 0 ? criticalQueueCount : null,
    },
    { label: 'All Complaints', path: '/department/all-complaints', icon: Layers },
    { label: 'Work Orders', path: '/department/work-orders', icon: Wrench },
    {
      label: 'Notifications',
      path: '/department/notifications',
      icon: Bell,
      badge: unreadCount > 0 ? unreadCount : null,
    },
    { label: 'Department Profile', path: '/department/profile', icon: User },
    { label: 'Reports & Analytics', path: '/department/reports', icon: BarChart3 },
    { label: 'Settings', path: '/department/settings', icon: Settings },
  ];

  const isNavActive = (path) => {
    if (path === '/department/complaints') {
      return (
        location.pathname === '/department/complaints' ||
        location.pathname.startsWith('/department/complaints/')
      );
    }
    return location.pathname === path || location.pathname.startsWith(`${path}/`);
  };

  return (
    <div
      style={cssVars}
      data-theme-mode={colorMode}
      className="dept-theme-root h-[100dvh] w-full overflow-hidden flex flex-col md:flex-row transition-colors duration-300"
    >
      {/* Mobile Header */}
      <div
        className="md:hidden shrink-0 z-40 flex items-center justify-between px-4 py-3 border-b backdrop-blur-md transition-colors duration-300"
        style={{
          background: palette.sidebarBg,
          borderColor: palette.border,
          color: palette.textPrimary,
        }}
      >
        <div className="flex items-center space-x-2.5 min-w-0">
          <div
            className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0 shadow-sm"
            style={{ backgroundColor: theme.primary, color: theme.onPrimary }}
          >
            <Building2 className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="font-bold text-sm truncate" title={departmentName}>
              {departmentName}
            </div>
            <div className="text-[10px] font-mono truncate" style={{ color: palette.textMuted }}>
              CIVICAI SMART CITY
            </div>
          </div>
        </div>
        <div className="flex items-center space-x-1.5 shrink-0">
          <button
            type="button"
            onClick={toggleColorMode}
            title={isLight ? 'Switch to Dark Mode' : 'Switch to Light Mode'}
            className="p-2 rounded-lg border transition-colors"
            style={{
              backgroundColor: palette.subtleBg,
              borderColor: palette.border,
              color: palette.textPrimary,
            }}
          >
            {isLight ? <Moon className="w-4 h-4" /> : <Sun className="w-4 h-4" />}
          </button>
          <button
            type="button"
            onClick={() => setSidebarOpen(!sidebarOpen)}
            aria-label="Toggle Menu"
            className="p-1.5 rounded-lg transition-colors"
            style={{ color: palette.textSecondary }}
          >
            {sidebarOpen ? <X className="w-6 h-6" /> : <Menu className="w-6 h-6" />}
          </button>
        </div>
      </div>

      {/* Mobile backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-950/50 backdrop-blur-xs md:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Fixed Full-Viewport Department Sidebar */}
      <aside
        className={`dept-sidebar fixed inset-y-0 left-0 z-50 w-64 shrink-0 overflow-hidden border-r backdrop-blur-xl flex flex-col transition-transform duration-300 md:static md:h-full md:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Brand & Department Identity */}
        <div
          className="p-3.5 shrink-0 border-b flex items-center space-x-3"
          style={{ borderColor: palette.border }}
        >
          <div
            className="w-9 h-9 rounded-xl flex items-center justify-center shrink-0 shadow-md transition-colors"
            style={{
              backgroundColor: theme.primary,
              color: theme.onPrimary,
              boxShadow: `0 8px 20px -6px rgba(${theme.primaryRgb}, 0.45)`,
            }}
          >
            <Building2 className="w-4 h-4" />
          </div>
          <div className="min-w-0 flex-1">
            <h1
              className="font-extrabold text-xs sm:text-sm leading-tight truncate"
              style={{ color: palette.textPrimary }}
              title={departmentName}
            >
              {departmentName}
            </h1>
            <span
              className="inline-block mt-0.5 text-[9px] font-mono font-semibold px-1.5 py-0.5 rounded border truncate max-w-full"
              style={{
                backgroundColor: palette.badgeBg,
                color: palette.badgeText,
                borderColor: `rgba(${theme.primaryRgb}, 0.35)`,
              }}
            >
              {theme.unitLabel}
            </span>
          </div>
        </div>

        {/* Navigation Links (independently scrollable only when screen height is ultra-constrained) */}
        <nav className="flex-1 min-h-0 overflow-y-auto px-2.5 py-2 space-y-0.5">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = isNavActive(item.path);
            return (
              <Link
                key={item.path}
                to={item.path}
                onClick={() => setSidebarOpen(false)}
                className={`flex items-center justify-between px-3 py-2 rounded-xl text-xs transition-all ${
                  active ? 'dept-nav-active font-semibold' : 'font-medium'
                }`}
                style={active ? undefined : { color: palette.textSecondary }}
                onMouseEnter={(e) => {
                  if (!active) {
                    e.currentTarget.style.backgroundColor = palette.subtleBg;
                    e.currentTarget.style.color = palette.textPrimary;
                  }
                }}
                onMouseLeave={(e) => {
                  if (!active) {
                    e.currentTarget.style.backgroundColor = 'transparent';
                    e.currentTarget.style.color = palette.textSecondary;
                  }
                }}
              >
                <span className="flex items-center space-x-3 min-w-0">
                  <Icon className="w-4 h-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                </span>
                {item.badge && (
                  <span
                    className="px-1.5 py-0.5 rounded-full text-[10px] font-bold shrink-0"
                    style={
                      active
                        ? { backgroundColor: 'rgba(255,255,255,0.22)', color: theme.onPrimary }
                        : { backgroundColor: theme.primary, color: theme.onPrimary }
                    }
                  >
                    {item.badge}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>

        {/* Theme Mode & Account Footer */}
        <div
          className="p-3 shrink-0 border-t space-y-2"
          style={{
            borderColor: palette.border,
            backgroundColor: palette.subtleBg,
          }}
        >
          <button
            type="button"
            onClick={toggleColorMode}
            className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-xl border text-xs font-semibold transition-all"
            style={{
              backgroundColor: palette.surfaceBg,
              borderColor: palette.border,
              color: palette.textPrimary,
            }}
          >
            <span className="flex items-center space-x-2">
              {isLight ? (
                <Sun className="w-3.5 h-3.5" style={{ color: theme.accent }} />
              ) : (
                <Moon className="w-3.5 h-3.5" style={{ color: theme.accent }} />
              )}
              <span>{isLight ? 'Light Theme' : 'Dark Theme'}</span>
            </span>
            <span
              className="text-[10px] font-mono px-1.5 py-0.5 rounded"
              style={{
                backgroundColor: palette.badgeBg,
                color: palette.badgeText,
              }}
            >
              {isLight ? 'LIGHT' : 'DARK'}
            </span>
          </button>

          <div className="flex items-center justify-between gap-2 px-1">
            <div className="min-w-0">
              <div className="text-xs font-semibold truncate" style={{ color: palette.textPrimary }}>
                {departmentName}
              </div>
              <div className="text-[10px] truncate" style={{ color: palette.textMuted }}>
                {departmentEmail}
              </div>
            </div>
            <div className="flex items-center space-x-1 shrink-0">
              <NotificationBell apiBase="/department" allPagePath="/department/notifications" />
              <button
                type="button"
                onClick={handleLogout}
                title="Logout"
                className="inline-flex items-center space-x-1 px-2.5 py-1.5 text-xs font-semibold text-rose-600 dark:text-rose-400 hover:bg-rose-500/10 rounded-lg transition shrink-0"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>Logout</span>
              </button>
            </div>
          </div>
        </div>
      </aside>

      {/* Independently Scrollable Right-Side Main Content */}
      <main className="relative flex-1 min-w-0 min-h-0 overflow-y-auto p-4 sm:p-6 lg:p-7">
        <DepartmentWatermark />
        <div className="relative z-10 w-full max-w-[1600px] mx-auto">
          <Outlet />
        </div>
      </main>
    </div>
  );
};

export const DepartmentLayout = () => {
  const { user } = useAuth();
  const departmentKey = user?.department_name || user?.name || user?.username;

  return (
    <DepartmentThemeProvider department={departmentKey}>
      <DepartmentLayoutShell />
    </DepartmentThemeProvider>
  );
};
