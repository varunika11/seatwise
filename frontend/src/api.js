// Small fetch wrapper for the SeatWise API. Every failure becomes an ApiError with a
// `kind`, so pages can show the right message without parsing status codes themselves.
import { clearToken, getToken } from "./auth.js";

export const SESSION_EXPIRED_EVENT = "seatwise:session-expired";

export class ApiError extends Error {
  constructor(kind, status, message, data = null) {
    super(message);
    this.kind = kind; // report | validation | too_large | unauthorized | rate_limited | not_found | bad_request | network | server
    this.status = status;
    this.data = data;
  }
}

function detailText(data, fallback) {
  if (data && typeof data.detail === "string") return data.detail;
  if (data && Array.isArray(data.detail)) {
    return data.detail.map((d) => d.msg || String(d)).join("; ");
  }
  return fallback;
}

async function readJson(response) {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

export async function request(path, { method = "GET", body, form, auth = false, raw = false } = {}) {
  const headers = {};
  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  let payload;
  if (form) {
    payload = form; // the browser sets the multipart boundary itself
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`/api${path}`, { method, headers, body: payload });
  } catch {
    throw new ApiError("network", 0, "Couldn't reach the server. Check your connection and try again.");
  }

  if (response.ok) {
    return raw ? response : readJson(response);
  }

  const data = await readJson(response);
  const status = response.status;
  if (status === 400 && data && data.ok === false && Array.isArray(data.errors)) {
    // A rejected CSV upload: the body is the full import report.
    throw new ApiError("report", status, "File rejected. Nothing was imported.", data);
  }
  if (status === 401) {
    // Only a 401 on an authorized request means the session ended. A 401 from the
    // login form itself is just wrong credentials, so no logout and no redirect.
    if (auth) {
      clearToken();
      window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
    }
    throw new ApiError("unauthorized", status, detailText(data, "Not signed in."), data);
  }
  const kinds = { 400: "bad_request", 404: "not_found", 413: "too_large", 422: "validation", 429: "rate_limited" };
  const kind = kinds[status] || "server";
  throw new ApiError(kind, status, detailText(data, "Something went wrong on the server. Try again."), data);
}

// --- endpoints -----------------------------------------------------------------

export const api = {
  login: (username, password) => request("/auth/login", { method: "POST", body: { username, password } }),
  upload: (kind, file) => {
    const form = new FormData();
    form.append("file", file);
    return request(`/${kind}/upload`, { method: "POST", form, auth: true });
  },
  summary: () => request("/dataset/summary", { auth: true }),
  runs: () => request("/runs", { auth: true }),
  createRuns: () => request("/runs", { method: "POST", body: {}, auth: true }),
  run: (id) => request(`/runs/${id}`, { auth: true }),
  allocations: (id) => request(`/runs/${id}/allocations`, { auth: true }),
  centers: () => request("/centers", { auth: true }),
  students: () => request("/students", { auth: true }),
  publish: (id) => request(`/runs/${id}/publish`, { method: "POST", auth: true }),
  lookup: (studentId, name) => request("/lookup", { method: "POST", body: { student_id: studentId, name } }),

  // The export needs the token, which a plain <a href> can't send: fetch it, then save the Blob.
  exportCsv: async (id) => {
    const response = await request(`/runs/${id}/export.csv`, { auth: true, raw: true });
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="?([^";]+)"?/);
    const filename = match ? match[1] : `seatwise_run_${id}.csv`;
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    return filename;
  },
};
