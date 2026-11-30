/* Hermes Media Carry dashboard — plain IIFE, React from the dashboard SDK. v0.1.0
   Read-only: overview, simulated MEDIA test (temp dir only), artwork. No remote assets. */
(function () {
  "use strict";
  var SDK = window.__HERMES_PLUGIN_SDK__;
  var React = SDK.React;
  var useState = SDK.hooks.useState;
  var useEffect = SDK.hooks.useEffect;
  var useCallback = SDK.hooks.useCallback;
  var C = SDK.components || {};
  var Button = C.Button || "button";
  var fetchJSON = SDK.fetchJSON;
  var API = "/api/plugins/media-carry";

  function el(type, props) {
    var kids = Array.prototype.slice.call(arguments, 2);
    return React.createElement.apply(React, [type, props || null].concat(kids));
  }

  function withProfile(path) {
    var profile = "";
    try { profile = (new URLSearchParams(window.location.search || "").get("profile") || "").trim(); }
    catch (e) { profile = ""; }
    if (!profile) return path;
    return path + (path.indexOf("?") >= 0 ? "&" : "?") + "profile=" + encodeURIComponent(profile);
  }

  function Banner() {
    var s = useState(null), src = s[0], setSrc = s[1];
    var f = useState(false), failed = f[0], setFailed = f[1];
    useEffect(function () {
      var url = null, live = true;
      var load = SDK.authedFetch ? SDK.authedFetch(withProfile(API + "/banner")) : fetch(withProfile(API + "/banner"));
      load.then(function (res) {
        if (!res || !res.ok) throw new Error("banner");
        return res.blob();
      }).then(function (blob) {
        if (!live) return;
        url = URL.createObjectURL(blob);
        setSrc(url);
      }).catch(function () { if (live) setFailed(true); });
      return function () { live = false; if (url) URL.revokeObjectURL(url); };
    }, []);
    var showArt = src && !failed;
    return el("figure", { className: "mediacarry-hero" + (showArt ? " has-art" : "") },
        showArt ? el("img", { className: "mediacarry-hero-img", src: src, alt: "Hermes Media Carry: the last line holds the picture." })
          : el("div", { className: "mediacarry-hero-fallback" },
              el("span", { className: "mediacarry-ring", "aria-hidden": "true" }),
              el("p", { className: "mediacarry-kicker" }, "Hermes Media Carry"),
              el("h2", { className: "mediacarry-title" }, "The last line holds the picture.")));
  }

  function Pill(props) {
    return el("div", { className: "mediacarry-pill" },
      el("span", { className: "mediacarry-pill-k" }, props.label),
      el("span", { className: "mediacarry-pill-v" + (props.tone ? " " + props.tone : "") }, props.value),
      props.sub ? el("span", { className: "mediacarry-pill-s" }, props.sub) : null);
  }

  function Bars(props) {
    var rows = props.rows || [];
    var max = rows.reduce(function (m, r) { return Math.max(m, r[1]); }, 0) || 1;
    if (!rows.length) return el("p", { className: "mediacarry-muted" }, props.empty || "Nothing yet.");
    return el("ul", { className: "mediacarry-bars" }, rows.map(function (r) {
      return el("li", { key: r[0] },
        el("span", { className: "mediacarry-bar-k" }, r[0]),
        el("span", { className: "mediacarry-bar-track" },
          el("span", { className: "mediacarry-bar-fill " + (r[2] || ""), style: { width: Math.max(4, Math.round(100 * r[1] / max)) + "%" } })),
        el("span", { className: "mediacarry-bar-v" }, String(r[1])));
    }));
  }

  function Card(props) {
    return el("section", { className: "mediacarry-card" + (props.wide ? " wide" : "") },
      el("header", { className: "mediacarry-card-h" },
        el("h3", null, props.title),
        props.hint ? el("span", { className: "mediacarry-muted" }, props.hint) : null),
      props.children);
  }

  function MediaCarryPage() {
    var o = useState(null), data = o[0], setData = o[1];
    var e = useState(null), err = e[0], setErr = e[1];
    var b = useState(null), busy = b[0], setBusy = b[1];
    var t = useState(null), test = t[0], setTest = t[1];

    var refresh = useCallback(function () {
      setBusy("refresh");
      return fetchJSON(withProfile(API + "/overview"))
        .then(function (r) { setData(r); setErr(null); })
        .catch(function (x) { setErr(String((x && x.message) || x)); })
        .finally(function () { setBusy(null); });
    }, []);

    function runTest() {
      setBusy("test");
      fetchJSON(withProfile(API + "/test"), {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}"
      }).then(function (r) { setTest(r); setErr(null); return refresh(); })
        .catch(function (x) { setErr(String((x && x.message) || x)); setBusy(null); });
    }

    useEffect(function () { refresh(); }, [refresh]);

    if (!data && !err) {
      return el("div", { className: "mediacarry-page mediacarry-loading", role: "status" },
        el("span", { className: "mediacarry-ring small", "aria-hidden": "true" }), " Reading Media Carry…");
    }

    var st = (data && data.stats) || {};
    var cfg = (data && data.config) || {};
    var history = (data && data.history) || [];
    var carried = st.carried || 0;
    var skipped = (st.reader_skipped || 0) + (st.stale_skipped || 0) + (st.missing_skipped || 0) + (st.root_skipped || 0);

    return el("div", { className: "mediacarry-page" },
      el("div", { className: "mediacarry-top" },
        el(Banner),
        el("div", { className: "mediacarry-side" },
          el("p", { className: "mediacarry-kicker" }, "Hermes Media Carry"),
          el("h2", { className: "mediacarry-title" }, "The last line holds the picture."),
          el("p", { className: "mediacarry-lede" },
            "If a tool printed a MEDIA path this turn and the model forgot to paste it, Media Carry appends that exact line so the file is shown. It never invents paths."),
          el("p", { className: "mediacarry-meta" },
            "v", (data && data.version) || "?", " · max age ", el("code", null, String(cfg.max_age_seconds || 0)), "s",
            " · cap ", el("code", null, String(cfg.max_keys || 0))),
          el("div", { className: "mediacarry-actions" },
            el(Button, { className: "mediacarry-btn", variant: "outline", size: "sm", onClick: runTest, disabled: !!busy,
                         title: "Simulate a forgotten MEDIA line in a temporary folder. Nothing is written into your directories." },
              busy === "test" ? "Running…" : "Simulate forgotten MEDIA"),
            el(Button, { className: "mediacarry-btn", variant: "outline", size: "sm", onClick: refresh, disabled: !!busy },
              busy === "refresh" ? "Refreshing…" : "Refresh status")),
          err ? el("p", { className: "mediacarry-error", role: "alert" }, err) : null)),
      el("div", { className: "mediacarry-pills" },
        el(Pill, { label: "Carried", value: String(carried), tone: carried ? "good" : "", sub: "appended by the hooks" }),
        el(Pill, { label: "Already present", value: String(st.already_present || 0), sub: "reply already had the line" }),
        el(Pill, { label: "Skipped", value: String(skipped),
                   sub: "reader " + (st.reader_skipped || 0) + " · stale " + (st.stale_skipped || 0) + " · missing " + (st.missing_skipped || 0) }),
        el(Pill, { label: "Outside media folders", value: String(st.root_skipped || 0), sub: "shell / MCP paths not carried" })),
      el("div", { className: "mediacarry-grid" },
        el(Card, { title: "Event counts", hint: "this profile, from plugin-data" },
          el(Bars, { rows: [
            ["carried", st.carried || 0, "good"],
            ["already present", st.already_present || 0, "calm"],
            ["reader skip", st.reader_skipped || 0, ""],
            ["stale skip", st.stale_skipped || 0, ""],
            ["missing skip", st.missing_skipped || 0, "bad"],
            ["outside folders", st.root_skipped || 0, ""]
          ], empty: "No events yet." })),
        el(Card, { title: "Configuration", hint: "plugins.entries.media-carry.settings" },
          el("dl", { className: "mediacarry-dl" },
            el("dt", null, "Max age"), el("dd", null, String(cfg.max_age_seconds || 0) + " s"),
            el("dt", null, "Pending cap"), el("dd", null, String(cfg.max_keys || 0)),
            el("dt", null, "Reader prefixes"), el("dd", null, (cfg.reader_prefixes || []).join(", ") || "defaults"),
            el("dt", null, "Confined prefixes"), el("dd", null, (cfg.confined_prefixes || []).join(", ") || "none"),
            el("dt", null, "Extra media folders"), el("dd", null, String(cfg.media_roots || 0)))),
        el(Card, { title: "Recent events", hint: "basenames only", wide: true },
          history.length ? el("ul", { className: "mediacarry-events" }, history.slice().reverse().map(function (ev, i) {
            var tone = ev.action === "carried" ? "good" : (ev.action === "missing_skipped" ? "bad" : (String(ev.action || "").indexOf("skip") >= 0 ? "warn" : ""));
            return el("li", { key: i, className: tone },
              el("span", { className: "mediacarry-mono" }, ev.action || ""), " ", ev.basename || "", ev.reason ? " — " + ev.reason : "");
          })) : el("p", { className: "mediacarry-muted" }, "Nothing carried or skipped yet in this profile.")),
        test ? el(Card, { title: "Simulation", hint: "temporary folder, cleaned up", wide: true },
          el("p", { className: test.carried ? "mediacarry-muted" : "mediacarry-error" },
            test.carried ? "The forgotten MEDIA line was appended (dry run: not counted), and the temporary folder was removed."
                         : "The simulation did not append a MEDIA line."),
          el("pre", { className: "mediacarry-pre" },
            "carried=" + String(!!test.carried)
            + "  tmp_exists_after=" + String(!!test.tmp_exists_after)
            + "  file_left_behind=" + String(!!test.file_left_behind)
            + (test.reply_tail ? "\n" + test.reply_tail : ""))) : null),
      el("footer", { className: "mediacarry-footer" }, "TOOL REPORTS IT · THE REPLY KEEPS IT · NOTHING IS INVENTED"));
  }

  window.__HERMES_PLUGINS__.register("media-carry", MediaCarryPage);
})();
