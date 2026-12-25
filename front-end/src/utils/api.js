import { API_BASE_URL } from '../config';
import { apiFetch } from './apiFetch';

// Small axios-like wrapper: api.get/post/put/patch/delete(endpoint, payload).
// Resolves to { data }; on a non-2xx status throws an Error with
// error.response = { status, data } so callers can show the server's message.
async function request(method, endpoint, payload) {
    const response = await apiFetch(`${API_BASE_URL}${endpoint}`, {
        method,
        headers: {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
        },
        credentials: 'include',
        body: payload !== undefined ? JSON.stringify(payload) : undefined,
    });

    if (!response.ok) {
        const error = new Error('HTTP error');
        error.response = { status: response.status, data: await response.json().catch(() => ({})) };
        throw error;
    }
    return { data: await response.json().catch(() => null) };
}

const api = {
    get: (endpoint) => request('GET', endpoint),
    post: (endpoint, payload) => request('POST', endpoint, payload),
    put: (endpoint, payload) => request('PUT', endpoint, payload),
    patch: (endpoint, payload) => request('PATCH', endpoint, payload),
    delete: (endpoint) => request('DELETE', endpoint),
};

export default api;
