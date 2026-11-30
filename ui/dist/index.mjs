import { jsxs as s, Fragment as B, jsx as e } from "react/jsx-runtime";
import { useAppApi as D, useAppInfo as V } from "@kirocrew/app-sdk";
import { PageHeader as j, StatCard as g, Card as f, CardTitle as v, Input as W, Btn as k, Badge as q } from "@kirocrew/app-sdk/ui";
import { useState as l, useCallback as F, useEffect as C } from "react";
const i = "/apps/poltergeist/api", $ = { pass: "All quiet", warn: "Restless", fail: "Haunted" };
function _() {
  const r = D(), { active: x } = V(), [a, P] = l(null), [y, A] = l([]), [d, T] = l(null), [m, b] = l(""), [c, N] = l(!1), [S, o] = l(""), [E, H] = l(!1), h = F(async () => {
    try {
      const [t, p, u, w] = await Promise.all([
        r.get(`${i}/latest`),
        r.get(`${i}/reports?limit=14`),
        r.get(`${i}/config`),
        r.get(`${i}/status`)
      ]);
      P(t.report ?? null), A(p.reports ?? []), T(u), b((R) => R || u.target), N(!!w.running), w.lastError && o(w.lastError);
    } catch {
      o("The Poltergeist backend is not answering. Check that the app is enabled.");
    } finally {
      H(!0);
    }
  }, [r]);
  C(() => {
    h();
  }, [h]), C(() => {
    if (x === !1) return;
    const t = setInterval(h, c ? 2e3 : 15e3);
    return () => clearInterval(t);
  }, [x, c, h]);
  async function L() {
    try {
      await r.put(`${i}/config`, { target: m }), o("Saved."), h();
    } catch {
      o("That address was refused. Use an http or https address, for example https://example.com");
    }
  }
  async function I() {
    o("");
    try {
      await r.put(`${i}/config`, { target: m }), await r.post(`${i}/haunt`, {}), N(!0);
    } catch {
      o("Could not start. Enter a server address first, and wait if a haunting is already running.");
    }
  }
  const n = a == null ? void 0 : a.metrics.relay;
  return /* @__PURE__ */ s(B, { children: [
    /* @__PURE__ */ e(j, { title: "Poltergeist", subtitle: "Haunts a PossessionKit server with simulated phones, every night" }),
    /* @__PURE__ */ s("div", { className: "px-6 pb-8 overflow-y-auto flex-1 min-h-0", children: [
      /* @__PURE__ */ s("div", { className: "grid gap-3.5 grid-cols-[repeat(auto-fit,minmax(150px,1fr))] mb-6", children: [
        /* @__PURE__ */ e(g, { label: "Verdict", value: c ? "Haunting…" : a ? $[a.verdict] : E ? "No run yet" : "…", accent: !0 }),
        /* @__PURE__ */ e(g, { label: "Phones", value: a ? String(a.phones) : "–" }),
        /* @__PURE__ */ e(g, { label: "Relay p95", value: (n == null ? void 0 : n.p95) != null ? `${n.p95} ms` : "–" }),
        /* @__PURE__ */ e(g, { label: "Input lost", value: (n == null ? void 0 : n.lossPct) != null ? `${n.lossPct}%` : "–" })
      ] }),
      /* @__PURE__ */ s(f, { children: [
        /* @__PURE__ */ e(v, { children: "Server to haunt" }),
        /* @__PURE__ */ s("div", { className: "flex gap-2 mt-2 flex-wrap", children: [
          /* @__PURE__ */ e("div", { className: "flex-1 min-w-[16rem]", children: /* @__PURE__ */ e(
            W,
            {
              "aria-label": "Server address",
              placeholder: "https://your-possessionkit-server",
              value: m,
              onChange: (t) => b(t.target.value),
              maxLength: 300
            }
          ) }),
          /* @__PURE__ */ e(k, { onClick: L, disabled: c, children: "Save" }),
          /* @__PURE__ */ e(k, { primary: !0, busy: c, onClick: I, disabled: !m.trim(), children: c ? "Haunting…" : "Haunt now" })
        ] }),
        d && /* @__PURE__ */ s("p", { className: "text-xs text-muted mt-2", children: [
          d.phones,
          " simulated phones for ",
          d.seconds,
          " s each night",
          d.schedule.enabled ? ` at ${String(d.schedule.hour).padStart(2, "0")}:00` : " (schedule off)",
          "."
        ] }),
        S && /* @__PURE__ */ e("p", { className: "text-sm mt-2", role: "status", children: S })
      ] }),
      (a == null ? void 0 : a.notes) && a.notes.length > 0 && /* @__PURE__ */ s(f, { children: [
        /* @__PURE__ */ e(v, { children: "What got worse" }),
        /* @__PURE__ */ e("ul", { className: "text-sm list-disc pl-5 mt-2", children: a.notes.map((t) => /* @__PURE__ */ e("li", { children: t }, t)) })
      ] }),
      a && /* @__PURE__ */ s(f, { children: [
        /* @__PURE__ */ s(v, { children: [
          "Latest run: ",
          new Date(a.startedAt).toLocaleString(),
          " (",
          a.durationS,
          " s",
          a.trigger ? `, ${a.trigger}` : "",
          ")"
        ] }),
        /* @__PURE__ */ e("ul", { className: "mt-2 text-sm", children: a.checks.map((t) => /* @__PURE__ */ s("li", { className: "py-1 border-b border-white/5", children: [
          /* @__PURE__ */ e(q, { variant: t.ok ? "ok" : t.severity === "warn" ? "warn" : "err", children: t.ok ? "ok" : t.severity === "warn" ? "warn" : "fail" }),
          " ",
          /* @__PURE__ */ e("strong", { children: t.name }),
          /* @__PURE__ */ s("span", { className: "text-muted", children: [
            " ",
            t.detail
          ] })
        ] }, t.name)) })
      ] }),
      y.length > 1 && /* @__PURE__ */ s(f, { children: [
        /* @__PURE__ */ e(v, { children: "Recent nights" }),
        /* @__PURE__ */ s("table", { className: "text-sm mt-2 w-full", children: [
          /* @__PURE__ */ e("thead", { children: /* @__PURE__ */ s("tr", { className: "text-left text-muted", children: [
            /* @__PURE__ */ e("th", { children: "When" }),
            /* @__PURE__ */ e("th", { children: "Verdict" }),
            /* @__PURE__ */ e("th", { children: "Relay p95" }),
            /* @__PURE__ */ e("th", { children: "Lost" })
          ] }) }),
          /* @__PURE__ */ e("tbody", { children: y.map((t) => {
            var p, u;
            return /* @__PURE__ */ s("tr", { children: [
              /* @__PURE__ */ e("td", { children: new Date(t.startedAt).toLocaleString() }),
              /* @__PURE__ */ e("td", { children: $[t.verdict] }),
              /* @__PURE__ */ s("td", { children: [
                ((p = t.metrics.relay) == null ? void 0 : p.p95) ?? "–",
                " ms"
              ] }),
              /* @__PURE__ */ s("td", { children: [
                ((u = t.metrics.relay) == null ? void 0 : u.lossPct) ?? "–",
                "%"
              ] })
            ] }, t.startedAt);
          }) })
        ] })
      ] })
    ] })
  ] });
}
export {
  _ as default
};
