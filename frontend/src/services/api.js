import axios from 'axios';

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
});

// Attach Authorization token to requests if available in localStorage
api.interceptors.request.use(
  (config) => {
    const isAuthLoginOrReg = config.url && (
      config.url.startsWith('/auth/login') ||
      config.url.startsWith('/auth/admin/login') ||
      config.url.startsWith('/auth/department/login') ||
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
    if (error.response && error.response.status === 401 && !reqUrl.includes('/login')) {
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

export default api;
