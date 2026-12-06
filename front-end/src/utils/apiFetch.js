import { API_BASE_URL } from '../config';

// fetch() for the Connecttr API. Sends cookies, and when the 30-minute access
// cookie has expired (401) it calls /auth/refresh once and retries the request
// (F1). Concurrent 401s share a single refresh. If the refresh fails, it fires
// "auth:expired" so AuthContext can send the user to the login page.

let refreshing = null;

export function refreshSession() {
  if (!refreshing) {
    refreshing = fetch(`${API_BASE_URL}/auth/refresh`, { method: 'POST', credentials: 'include' })
      .then((r) => r.ok)
      .catch(() => false)
      .finally(() => {
        // Let the next expiry trigger a new refresh
        setTimeout(() => { refreshing = null; }, 0);
      });
  }
  return refreshing;
}

function isApiUrl(url) {
  return typeof url === 'string' && url.startsWith(API_BASE_URL);
}

export async function apiFetch(url, options = {}) {
  const opts = { credentials: 'include', ...options };
  const res = await fetch(url, opts);
  if (res.status !== 401 || !isApiUrl(url) || url.includes('/auth/refresh')) {
    return res;
  }
  const ok = await refreshSession();
  if (!ok) {
    window.dispatchEvent(new Event('auth:expired'));
    return res;
  }
  return fetch(url, opts);
}

export default apiFetch;
