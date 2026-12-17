import axios from 'axios';

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Attach Authorization token to requests if available in localStorage
api.interceptors.request.use(
  (config) => {
    const isAuthLoginOrReg = config.url && (
      config.url.startsWith('/auth/login') ||
      config.url.startsWith('/auth/admin/login') ||
      config.url.startsWith('/auth/department/login') ||
      config.url.startsWith('/auth/department/forgot-password') ||
      config.url.startsWith('/auth/register')
    );
    const token = localStorage.getItem('civicai_token');
    if (token && !isAuthLoginOrReg) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Intercept 401 responses to clear session if expired
api.interceptors.response.use(
  (response) => response,
  (error) => {
    const reqUrl = error.config?.url || '';
    const onLoginPage = window.location.pathname.includes('/login');
    const isPasswordCheckAction =
      reqUrl.includes('/change-password') ||
      reqUrl.includes('/client/account/deactivate') ||
      reqUrl.includes('/client/account/delete') ||
      reqUrl === '/client/account' ||
      reqUrl.includes('/department/account/deactivate') ||
      reqUrl.includes('/department/account/delete') ||
      reqUrl === '/department/account';
    const errMsg = String(error.response?.data?.error || '').toLowerCase();
    const isSessionAuthError =
      !isPasswordCheckAction ||
      errMsg.includes('session') ||
      errMsg.includes('token') ||
      errMsg.includes('expired');

    if (error.response && error.response.status === 401 && !reqUrl.includes('/login') && isSessionAuthError) {
      if (localStorage.getItem('civicai_token')) {
        localStorage.removeItem('civicai_token');
        localStorage.removeItem('civicai_user');
        if (!onLoginPage) {
          window.location.href = '/login';
        }
      }
    }
    return Promise.reject(error);
  }
);

export const openProtectedAttachment = async (relativePath) => {
  if (!relativePath) return;
  const clean = String(relativePath).replace(/^\/+/, '');
  try {
    const res = await api.get(`/${clean}`, { baseURL: '/', responseType: 'blob' });
    const blobUrl = URL.createObjectURL(res.data);
    window.open(blobUrl, '_blank', 'noopener,noreferrer');
    setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
  } catch (err) {
    alert(err?.response?.data?.error || 'Unable to access attachment: authorization denied or file missing.');
  }
};

export default api;
