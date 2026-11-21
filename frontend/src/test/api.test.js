import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, SESSION_EXPIRED_EVENT, api, request } from "../api.js";
import { getToken, setToken } from "../auth.js";

function respond(status, body) {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

let fetchMock;
beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  localStorage.clear();
});
afterEach(() => vi.unstubAllGlobals());

async function failure(promise) {
  try {
    await promise;
  } catch (e) {
    return e;
  }
  throw new Error("expected the request to fail");
}

describe("error normalisation", () => {
  it("400 with ok:false is the import report", async () => {
    const report = { ok: false, total_rows: 2, imported: 0, errors: [{ row: 3, column: "capacity", message: "bad" }],
      geocoded: 0, cache_hits: 0 };
    fetchMock.mockResolvedValue(respond(400, report));
    const e = await failure(request("/centers/upload", { method: "POST", auth: true }));
    expect(e).toBeInstanceOf(ApiError);
    expect(e.kind).toBe("report");
    expect(e.data.errors).toEqual(report.errors);
  });

  it("422 is a validation error carrying FastAPI's detail list", async () => {
    fetchMock.mockResolvedValue(respond(422, { detail: [{ msg: "Field required" }] }));
    const e = await failure(request("/runs", { method: "POST", auth: true }));
    expect(e.kind).toBe("validation");
    expect(e.message).toBe("Field required");
  });

  it.each([
    [400, { detail: "upload centers and students first" }, "bad_request"],
    [404, { detail: "run not found" }, "not_found"],
    [413, { detail: "file too large (limit 2 MB)" }, "too_large"],
    [429, { detail: "too many" }, "rate_limited"],
    [500, undefined, "server"],
  ])("status %s maps to %s", async (status, body, kind) => {
    fetchMock.mockResolvedValue(respond(status, body));
    const e = await failure(request("/x", { auth: true }));
    expect(e.kind).toBe(kind);
  });

  it("network failure", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    expect((await failure(request("/x"))).kind).toBe("network");
  });
});

describe("auth header and 401 handling", () => {
  it("sends the token only when one exists", async () => {
    fetchMock.mockResolvedValue(respond(200, []));
    await request("/runs", { auth: true });
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBeUndefined();
    setToken("abc");
    await request("/runs", { auth: true });
    expect(fetchMock.mock.calls[1][1].headers.Authorization).toBe("Bearer abc");
  });

  it("401 on an authorized request clears the token and fires session-expired", async () => {
    setToken("abc");
    const listener = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, listener);
    fetchMock.mockResolvedValue(respond(401, { detail: "token expired" }));
    const e = await failure(request("/runs", { auth: true }));
    window.removeEventListener(SESSION_EXPIRED_EVENT, listener);
    expect(e.kind).toBe("unauthorized");
    expect(getToken()).toBeNull();
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("401 from the login form doesn't log out or redirect", async () => {
    setToken("existing");
    const listener = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, listener);
    fetchMock.mockResolvedValue(respond(401, { detail: "invalid username or password" }));
    const e = await failure(api.login("admin", "wrong"));
    window.removeEventListener(SESSION_EXPIRED_EVENT, listener);
    expect(e.kind).toBe("unauthorized");
    expect(getToken()).toBe("existing");
    expect(listener).not.toHaveBeenCalled();
  });
});
