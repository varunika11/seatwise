// The admin token lives in localStorage (simple; the README notes the XSS trade-off).
// Every access is wrapped: storage can be blocked (private mode, strict settings).
const KEY = "seatwise-token";

export function getToken() {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function setToken(token) {
  try {
    localStorage.setItem(KEY, token);
  } catch {
    /* storage blocked: the session just won't survive a reload */
  }
}

export function clearToken() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* nothing to clear */
  }
}
