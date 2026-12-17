import React, { useState, useEffect } from 'react';
import { Outlet, Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import api from '../services/api';
import { 
  Shield, PlusCircle, ListOrdered, Bell, User, 
  LogOut, Menu, X, Home, Sun, Moon 
} from 'lucide-react';
import { NotificationBell } from '../components/ui/NotificationBell';

export const ClientLayout = () => {
  const { user, logout } = useAuth();
  const { isLight, toggleColorMode } = useTheme();
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);

  useEffect(() => {
    let active = true;
    const loadUnread = async () => {
      try {
        const res = await api.get('/client/notifications');
        if (!active) return;
        const cnt = res.data?.unread_count ?? (res.data?.notifications || []).filter((n) => !n.is_read).length;
        setUnreadCount(cnt);
      } catch {
        // ignore background poll errors
      }
    };
    loadUnread();
    const timer = setInterval(loadUnread, 8000);
    window.addEventListener('focus', loadUnread);
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener('focus', loadUnread);
    };
  }, [location.pathname]);

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  const navItems = [
    { label: 'Citizen Portal', path: '/client/dashboard', icon: Home },
    { label: 'File New Complaint', path: '/client/new-complaint', icon: PlusCircle, highlight: true },
    { label: 'My Complaints', path: '/client/complaints', icon: ListOrdered },
    { label: 'Notifications', path: '/client/notifications', icon: Bell, badge: unreadCount > 0 ? unreadCount : null },
    { label: 'My Profile', path: '/client/profile', icon: User },
  ];

  return (
    <div className="min-h-screen bg-slate-950 flex flex-col text-slate-100">
      {/* Top Navbar */}
      <header className="bg-slate-900/90 backdrop-blur-md border-b border-slate-800 sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-civic-600 to-emerald-600 flex items-center justify-center shadow-lg shadow-civic-950/50">
              <Shield className="w-5 h-5 text-white" />
            </div>
            <div>
              <span className="font-extrabold text-base tracking-tight text-white">CIVIC<span className="text-civic-400">AI</span></span>
              <span className="hidden sm:inline-block ml-2 text-[10px] text-slate-400 border border-slate-800 px-1.5 py-0.5 rounded">
                CITIZEN RESPONSE PORTAL
              </span>
            </div>
          </div>

          {/* Desktop Navigation */}
          <nav className="hidden md:flex items-center space-x-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = location.pathname === item.path;
              return (
                <Link
                  key={item.path}
                  to={item.path}
                  className={`flex items-center space-x-2 px-3.5 py-2 rounded-xl text-xs font-medium transition-all ${
                    item.highlight
                      ? 'bg-civic-600 hover:bg-civic-500 text-white font-semibold shadow-lg shadow-civic-900/30 mr-2'
                      : active
                      ? 'bg-civic-50 text-civic-700 border border-civic-200 font-semibold dark:bg-slate-800 dark:text-white dark:border-slate-700'
                      : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-200'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span>{item.label}</span>
                  {item.badge && (
                    <span className="ml-1 px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-rose-600 text-white">
                      {item.badge}
                    </span>
                  )}
                </Link>
              );
            })}

            <div className="h-5 w-px bg-slate-300 dark:bg-slate-800 mx-2" />

            <div className="flex items-center space-x-2 pl-2">
              <button
                type="button"
                onClick={toggleColorMode}
                title={isLight ? 'Switch to Dark Mode' : 'Switch to Light Mode'}
                className="p-1.5 text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 rounded-lg transition"
              >
                {isLight ? <Moon className="w-4 h-4" /> : <Sun className="w-4 h-4 text-amber-400" />}
              </button>
              <NotificationBell apiBase="/client" allPagePath="/client/notifications" />
              <span className="text-xs text-slate-300 font-medium">{user?.name}</span>
              <button
                onClick={handleLogout}
                title="Logout"
                className="p-1.5 text-slate-400 hover:text-rose-400 hover:bg-rose-950/30 rounded-lg transition"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          </nav>

          {/* Mobile hamburger */}
          <div className="md:hidden flex items-center space-x-2">
            <button
              onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
              className="p-2 text-slate-400 hover:text-white"
            >
              {mobileMenuOpen ? <X className="w-6 h-6" /> : <Menu className="w-6 h-6" />}
            </button>
          </div>
        </div>

        {/* Mobile dropdown */}
        {mobileMenuOpen && (
          <div className="md:hidden border-t border-slate-800 px-4 pt-2 pb-4 space-y-1 bg-slate-900">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = location.pathname === item.path;
              return (
                <Link
                  key={item.path}
                  to={item.path}
                  onClick={() => setMobileMenuOpen(false)}
                  className={`flex items-center space-x-3 px-3 py-2.5 rounded-xl text-xs font-medium ${
                    active ? 'bg-civic-600 text-white' : 'text-slate-300 hover:bg-slate-800'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span>{item.label}</span>
                  {item.badge && (
                    <span className="ml-1 px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-rose-600 text-white">
                      {item.badge}
                    </span>
                  )}
                </Link>
              );
            })}
            <button
              onClick={handleLogout}
              className="w-full text-left flex items-center space-x-3 px-3 py-2.5 rounded-xl text-xs font-medium text-rose-400 hover:bg-rose-950/30"
            >
              <LogOut className="w-4 h-4" />
              <span>Logout</span>
            </button>
          </div>
        )}
      </header>

      {/* Main Container */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 flex-1 w-full">
        <Outlet />
      </main>
    </div>
  );
};
