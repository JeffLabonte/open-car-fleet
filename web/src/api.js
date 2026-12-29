export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export function csrfTokenFromCookie(cookie = document.cookie) {
  const value = cookie.split('; ').find((item) => item.startsWith('csrftoken='))?.split('=').slice(1).join('=');
  return value ? decodeURIComponent(value) : '';
}

export async function requestJson(path, options = {}) {
  const csrf = csrfTokenFromCookie();
  const response = await fetch(path, {
    credentials: 'include',
    headers: {
      Accept: 'application/json',
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...(csrf ? { 'X-CSRFToken': csrf } : {}),
      ...options.headers,
    },
    ...options,
  });
  if (!response.ok) {
    let message = `Request failed with status ${response.status}`;
    try {
      const payload = await response.json();
      message = payload.error?.message || payload.detail?.message || payload.detail || payload.message || message;
    } catch {
      // Preserve the status-based message when the response is not JSON.
    }
    throw new ApiError(response.status, message);
  }
  return response.status === 204 ? null : response.json();
}
