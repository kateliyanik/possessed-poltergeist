import { jsxs as a, Fragment as I, jsx as e } from "react/jsx-runtime";
import { useAppApi as D, useAppInfo as V } from "@kirocrew/app-sdk";
import { PageHeader as j, StatCard as g, Card as f, CardTitle as b } from "@kirocrew/app-sdk/ui";
import { useState as l, useCallback as B, useEffect as C } from "react";
const i = "/api/apps/poltergeist", $ = { pass: "All quiet", warn: "Restless", fail: "Haunted" };
function M() {
  const r = D(), { active: v } = V(), [s, k] = l(null), [w, P] = l([]), [d, A] = l(null), [m, y] = l(""), [o, N] = l(!1), [S, c] = l(""), [T, E] = l(!1), h = B(async () => {
    try {
      const [t, p, u, x] = await Promise.all([
        r.get(`${i}/latest`),
        r.get(`${i}/reports?limit=14`),
        r.get(`${i}/config`),
        r.get(`${i}/status`)
      ]);
      k(t.report ?? null), P(p.reports ?? []), A(u), y((R) => R || u.target), N(!!x.running), x.lastError && c(x.lastError);
    } catch {
      c("The Poltergeist backend is not answering. Check that the app is enabled.");
    } finally {
      E(!0);
    }
  }, [r]);
  C(() => {
    h();
  }, [h]), C(() => {
    if (v === !1) return;
    const t = setInterval(h, o ? 2e3 : 15e3);
    return () => clearInterval(t);
  }, [v, o, h]);
  async function H() {
    try {
      await r.put(`${i}/config`, { target: m }), c("Saved."), h();
    } catch {
      c("That address was refused. Use an http or https address, for example https://example.com");
    }
  }
  async function L() {
    c("");
    try {
      await r.put(`${i}/config`, { target: m }), await r.post(`${i}/haunt`, {}), N(!0);
    } catch {
      c("Could not start. Enter a server address first, and wait if a haunting is already running.");
    }
  }
  const n = s == null ? void 0 : s.metrics.relay;
  return /* @__PURE__ */ a(I, { children: [
    /* @__PURE__ */ e(j, { title: "Poltergeist", subtitle: "Haunts a PossessionKit server with simulated phones, every night" }),
    /* @__PURE__ */ a("div", { className: "px-6 pb-8 overflow-y-auto flex-1 min-h-0", children: [
      /* @__PURE__ */ a("div", { className: "grid gap-3.5 grid-cols-[repeat(auto-fit,minmax(150px,1fr))] mb-6", children: [
        /* @__PURE__ */ e(g, { label: "Verdict", value: o ? "Haunting…" : s ? $[s.verdict] : T ? "No run yet" : "…", accent: !0 }),
        /* @__PURE__ */ e(g, { label: "Phones", value: s ? String(s.phones) : "–" }),
        /* @__PURE__ */ e(g, { label: "Relay p95", value: (n == null ? void 0 : n.p95) != null ? `${n.p95} ms` : "–" }),
        /* @__PURE__ */ e(g, { label: "Input lost", value: (n == null ? void 0 : n.lossPct) != null ? `${n.lossPct}%` : "–" })
      ] }),
      /* @__PURE__ */ a(f, { children: [
        /* @__PURE__ */ e(b, { children: "Server to haunt" }),
        /* @__PURE__ */ a("div", { className: "flex gap-2 mt-2 flex-wrap", children: [
          /* @__PURE__ */ e(
            "input",
            {
              className: "flex-1 min-w-[16rem] rounded border border-white/10 bg-black/20 px-3 py-2 text-sm",
              "aria-label": "Server address",
              placeholder: "https://your-possessionkit-server",
              value: m,
              onChange: (t) => y(t.target.value),
              maxLength: 300
            }
          ),
          /* @__PURE__ */ e("button", { className: "rounded border border-white/20 px-3 py-2 text-sm", onClick: H, disabled: o, children: "Save" }),
          /* @__PURE__ */ e("button", { className: "rounded bg-orange-500 text-black font-semibold px-3 py-2 text-sm", onClick: L, disabled: o || !m.trim(), children: o ? "Haunting…" : "Haunt now" })
        ] }),
        d && /* @__PURE__ */ a("p", { className: "text-xs text-muted mt-2", children: [
          d.phones,
          " simulated phones for ",
          d.seconds,
          " s each night",
          d.schedule.enabled ? ` at ${String(d.schedule.hour).padStart(2, "0")}:00` : " (schedule off)",
          "."
        ] }),
        S && /* @__PURE__ */ e("p", { className: "text-sm mt-2", role: "status", children: S })
      ] }),
      (s == null ? void 0 : s.notes) && s.notes.length > 0 && /* @__PURE__ */ a(f, { children: [
        /* @__PURE__ */ e(b, { children: "What got worse" }),
        /* @__PURE__ */ e("ul", { className: "text-sm list-disc pl-5 mt-2", children: s.notes.map((t) => /* @__PURE__ */ e("li", { children: t }, t)) })
      ] }),
      s && /* @__PURE__ */ a(f, { children: [
        /* @__PURE__ */ a(b, { children: [
          "Latest run: ",
          new Date(s.startedAt).toLocaleString(),
          " (",
          s.durationS,
          " s",
          s.trigger ? `, ${s.trigger}` : "",
          ")"
        ] }),
        /* @__PURE__ */ e("ul", { className: "mt-2 text-sm", children: s.checks.map((t) => /* @__PURE__ */ a("li", { className: "py-1 border-b border-white/5", children: [
          /* @__PURE__ */ a("strong", { children: [
            t.ok ? "✓" : t.severity === "warn" ? "!" : "✗",
            " ",
            t.name
          ] }),
          /* @__PURE__ */ a("span", { className: "text-muted", children: [
            " ",
            t.detail
          ] })
        ] }, t.name)) })
      ] }),
      w.length > 1 && /* @__PURE__ */ a(f, { children: [
        /* @__PURE__ */ e(b, { children: "Recent nights" }),
        /* @__PURE__ */ a("table", { className: "text-sm mt-2 w-full", children: [
          /* @__PURE__ */ e("thead", { children: /* @__PURE__ */ a("tr", { className: "text-left text-muted", children: [
            /* @__PURE__ */ e("th", { children: "When" }),
            /* @__PURE__ */ e("th", { children: "Verdict" }),
            /* @__PURE__ */ e("th", { children: "Relay p95" }),
            /* @__PURE__ */ e("th", { children: "Lost" })
          ] }) }),
          /* @__PURE__ */ e("tbody", { children: w.map((t) => {
            var p, u;
            return /* @__PURE__ */ a("tr", { children: [
              /* @__PURE__ */ e("td", { children: new Date(t.startedAt).toLocaleString() }),
              /* @__PURE__ */ e("td", { children: $[t.verdict] }),
              /* @__PURE__ */ a("td", { children: [
                ((p = t.metrics.relay) == null ? void 0 : p.p95) ?? "–",
                " ms"
              ] }),
              /* @__PURE__ */ a("td", { children: [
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
  M as default
};
