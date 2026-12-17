import React from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ThemeProvider } from './context/ThemeContext';

// Layouts
import { AdminLayout } from './layouts/AdminLayout';
import { DepartmentLayout } from './layouts/DepartmentLayout';
import { ClientLayout } from './layouts/ClientLayout';

// Auth Pages
import { Login } from './pages/auth/Login';
import { Register } from './pages/auth/Register';

// Client Pages
import { ClientDashboard } from './pages/client/Dashboard';
import { NewComplaint } from './pages/client/NewComplaint';
import { MyComplaints } from './pages/client/MyComplaints';
import { CitizenComplaintDetail } from './pages/client/ComplaintDetail';
import { ClientNotifications } from './pages/client/Notifications';
import { ClientProfile } from './pages/client/Profile';

// Department Pages
import { DepartmentDashboard } from './pages/department/Dashboard';
import { DepartmentComplaints } from './pages/department/Complaints';
import { DepartmentSharedComplaints } from './pages/department/SharedComplaints';
import { DepartmentCriticalComplaints } from './pages/department/CriticalComplaints';
import { DepartmentAllComplaints } from './pages/department/AllComplaints';
import { DepartmentCrossComplaintDetail } from './pages/department/AllComplaintDetail';
import { DepartmentWorkOrders } from './pages/department/WorkOrders';
import { DepartmentComplaintDetail } from './pages/department/ComplaintDetail';
import { DepartmentNotifications } from './pages/department/Notifications';
import { DepartmentProfile } from './pages/department/Profile';
import { DepartmentReports } from './pages/department/Reports';
import { DepartmentSettings } from './pages/department/Settings';
import { ForcePasswordChange } from './pages/department/ForcePasswordChange';

// Admin Pages
import { AdminDashboard } from './pages/admin/Dashboard';
import { AdminComplaints } from './pages/admin/Complaints';
import { AdminComplaintDetail } from './pages/admin/ComplaintDetail';
import { CriticalComplaints } from './pages/admin/Critical';
import { UrgentComplaints } from './pages/admin/Urgent';
import { EmergencyCommandCenter } from './pages/admin/Emergency';
import { AdminDepartments } from './pages/admin/Departments';
import { AdminManagement } from './pages/admin/Admins';
import { AdminUsers } from './pages/admin/Users';
import { AdminAnalytics } from './pages/admin/Analytics';
import { AdminAuditLogs } from './pages/admin/AuditLogs';
import { DepartmentInsights } from './pages/admin/DepartmentInsights';
import { AdminProfile } from './pages/admin/Profile';
import { AdminNotifications } from './pages/admin/Notifications';

// Route Guards
const ProtectedRoute = ({ children, allowedRoles }) => {
  const { user, loading, isAuthenticated } = useAuth();
  const location = useLocation();

  if (loading) {
    return <div className="min-h-screen bg-slate-950 flex items-center justify-center text-slate-400 text-xs">Authenticating CivicAI session...</div>;
  }

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    // Redirect to their respective authorized root
    if (user.role === 'SUPER_ADMIN' || user.role === 'ADMIN') return <Navigate to="/admin/dashboard" replace />;
    if (user.role === 'DEPARTMENT') {
      return <Navigate to={user.must_change_password ? '/department/force-password-change' : '/department/dashboard'} replace />;
    }
    return <Navigate to="/client/dashboard" replace />;
  }

  if (
    user.role === 'DEPARTMENT' &&
    user.must_change_password &&
    location.pathname !== '/department/force-password-change'
  ) {
    return <Navigate to="/department/force-password-change" replace />;
  }

  return children;
};

const RootRedirect = () => {
  const { user, isAuthenticated, loading } = useAuth();
  if (loading) return null;
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (user.role === 'SUPER_ADMIN' || user.role === 'ADMIN') return <Navigate to="/admin/dashboard" replace />;
  if (user.role === 'DEPARTMENT') return <Navigate to="/department/dashboard" replace />;
  return <Navigate to="/client/dashboard" replace />;
};

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
        <Routes>
          {/* Public Authentication */}
          <Route path="/login" element={<Login />} />
          <Route path="/admin/login" element={<Login />} />
          <Route path="/department/login" element={<Login />} />
          <Route path="/register" element={<Register />} />

          {/* Citizen Routes */}
          <Route
            path="/client"
            element={
              <ProtectedRoute allowedRoles={['CLIENT']}>
                <ClientLayout />
              </ProtectedRoute>
            }
          >
            <Route path="dashboard" element={<ClientDashboard />} />
            <Route path="new-complaint" element={<NewComplaint />} />
            <Route path="complaints" element={<MyComplaints />} />
            <Route path="complaints/:id" element={<CitizenComplaintDetail />} />
            <Route path="notifications" element={<ClientNotifications />} />
            <Route path="profile" element={<ClientProfile />} />
          </Route>

          {/* Department Mandatory Password Change Route */}
          <Route
            path="/department/force-password-change"
            element={
              <ProtectedRoute allowedRoles={['DEPARTMENT']}>
                <ForcePasswordChange />
              </ProtectedRoute>
            }
          />

          {/* Department Routes */}
          <Route
            path="/department"
            element={
              <ProtectedRoute allowedRoles={['DEPARTMENT']}>
                <DepartmentLayout />
              </ProtectedRoute>
            }
          >
            <Route path="dashboard" element={<DepartmentDashboard />} />
            <Route path="complaints" element={<DepartmentComplaints />} />
            <Route path="shared-complaints" element={<DepartmentSharedComplaints />} />
            <Route path="critical-complaints" element={<DepartmentCriticalComplaints />} />
            <Route path="all-complaints" element={<DepartmentAllComplaints />} />
            <Route path="all-complaints/:id" element={<DepartmentCrossComplaintDetail />} />
            <Route path="work-orders" element={<DepartmentWorkOrders />} />
            <Route path="complaints/:id" element={<DepartmentComplaintDetail />} />
            <Route path="notifications" element={<DepartmentNotifications />} />
            <Route path="profile" element={<DepartmentProfile />} />
            <Route path="reports" element={<DepartmentReports />} />
            <Route path="settings" element={<DepartmentSettings />} />
          </Route>

          {/* Administrator Routes */}
          <Route
            path="/admin"
            element={
              <ProtectedRoute allowedRoles={['ADMIN', 'SUPER_ADMIN']}>
                <AdminLayout />
              </ProtectedRoute>
            }
          >
            <Route path="dashboard" element={<AdminDashboard />} />
            <Route path="complaints" element={<AdminComplaints />} />
            <Route path="complaints/:id" element={<AdminComplaintDetail />} />
            <Route path="critical" element={<CriticalComplaints />} />
            <Route path="urgent" element={<UrgentComplaints />} />
            <Route path="emergency" element={<EmergencyCommandCenter />} />
            <Route path="emergency/:id" element={<EmergencyCommandCenter />} />
            <Route path="departments" element={<AdminDepartments />} />
            <Route
              path="admins"
              element={
                <ProtectedRoute allowedRoles={['SUPER_ADMIN']}>
                  <AdminManagement />
                </ProtectedRoute>
              }
            />
            <Route path="users" element={<AdminUsers />} />
            <Route path="analytics" element={<AdminAnalytics />} />
            <Route path="department-insights" element={<DepartmentInsights />} />
            <Route path="audit-logs" element={<AdminAuditLogs />} />
            <Route path="notifications" element={<AdminNotifications />} />
            <Route path="profile" element={<AdminProfile />} />
          </Route>

          {/* Default Fallback */}
          <Route path="/" element={<RootRedirect />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  </ThemeProvider>
  );
}
