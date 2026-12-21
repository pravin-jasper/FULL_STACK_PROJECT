// Keep Bearer auth tokens strictly in JS memory rather than localStorage/sessionStorage
let accessTokenMemory = null;
let refreshTokenMemory = null;
let currentUserMemory = null;

export function getStoredAccessToken() {
  return accessTokenMemory;
}

export function saveAuthSession(access, refresh, user) {
  accessTokenMemory = access;
  refreshTokenMemory = refresh;
  currentUserMemory = user;
}

export function clearAuthSession() {
  accessTokenMemory = null;
  refreshTokenMemory = null;
  currentUserMemory = null;
}

export function getStoredUser() {
  return currentUserMemory || null;
}

async function refreshAccessToken() {
  if (!refreshTokenMemory) return null;
  try {
    const res = await fetch('/api/accounts/token/refresh/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh: refreshTokenMemory }),
    });
    if (!res.ok) return null;
    const data = await res.json();
    if (data.access) {
      accessTokenMemory = data.access;
      return data.access;
    }
    return null;
  } catch {
    return null;
  }
}

export async function apiRequest(url, options = {}, retry = true) {
  const token = getStoredAccessToken();
  const headers = new Headers(options.headers || {});
  if (!headers.has('Content-Type') && options.body && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const res = await fetch(url, { ...options, headers });

  if (res.status === 401 && retry && refreshTokenMemory) {
    const newAccess = await refreshAccessToken();
    if (newAccess) {
      return apiRequest(url, options, false);
    }
    clearAuthSession();
  }

  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { error: text };
  }

  if (!res.ok) {
    const errMsg =
      typeof data === 'object' && data && 'error' in data
        ? String(data.error)
        : `Request failed (${res.status})`;
    throw new Error(errMsg);
  }

  return data;
}

export function downloadAuthorizedFile(url, filename) {
  const token = getStoredAccessToken();
  fetch(url, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
    .then((r) => {
      if (!r.ok) throw new Error('Download failed');
      return r.blob();
    })
    .then((blob) => {
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = objUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objUrl);
    })
    .catch((err) => {
      console.error(err);
    });
}

export function downloadSvgAsFile(svgMarkup, filename) {
  const blob = new Blob([svgMarkup], { type: 'image/svg+xml;charset=utf-8' });
  const objUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = objUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(objUrl);
}

export function svgToDataUrl(svgMarkup) {
  return `data:image/svg+xml;utf8,${encodeURIComponent(svgMarkup)}`;
}
