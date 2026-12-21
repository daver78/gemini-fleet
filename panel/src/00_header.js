(() => {
  'use strict';

  // Cleanly replace any prior mount
  if (window.__ZED_FLEET_PANEL__ && typeof window.__ZED_FLEET_PANEL__.destroy === 'function') {
    try { window.__ZED_FLEET_PANEL__.destroy(); } catch (_) {}
  }

  // =========================================================================
  // 1. Snapshot WIZ_global_data BEFORE unwiring Gemini's Angular UI
  // =========================================================================
  const INITIAL_WIZ = (() => {
    const w = window.WIZ_global_data || {};
    const m = location.pathname.match(/^\/u\/(\d+)\//);
    return {
      acct: m ? parseInt(m[1], 10) : 0,
      at: w.SNlM0e || null,
      bl: w.cfb2h || null,
      fsid: w.FdrFJe || null,
      email: w.oPEP7c || null,
      gaiaId: w.W3Yyqf || null,
    };
  })();

  // =========================================================================
  // 2. Unwire Gemini's Angular/WebChannel UI & lingering timers
  // =========================================================================
  function unwireGeminiUi() {
    try {
      const sentinel = window.setTimeout(() => {}, 0);
      for (let id = 1; id <= sentinel; id++) {
        window.clearTimeout(id);
        window.clearInterval(id);
      }
    } catch (_) {}

    const removeSelectors = [
      'chat-app-orchestrator',
      'chat-app',
      '.cdk-overlay-container',
      'mat-dialog-container',
      'bard-sidenav-container',
      '#zed-fleet-root',
      '#zed-fleet-style',
    ];
    for (const sel of removeSelectors) {
      for (const node of document.querySelectorAll(sel)) {
        try { node.remove(); } catch (_) {}
      }
    }
    for (const child of Array.from(document.body.children)) {
      if (child.tagName !== 'SCRIPT' && child.tagName !== 'LINK' && child.tagName !== 'STYLE') {
        child.style.display = 'none';
      }
    }
    document.title = 'Zed · Gemini Fleet Control Panel';
  }

  // =========================================================================
  // 3. Constants, Regexes & Trusted-Types-Safe DOM Helper (zero innerHTML)
  // =========================================================================
  let USAGE_QUERY_SIG = (() => {
    try { return localStorage.getItem('__zedUsageQsig_v1') || '2/yV6ogJH305BmDAuEcd/qMMe5cm2NO9iZW2ahPv/ynt0='; }
    catch (_) { return '2/yV6ogJH305BmDAuEcd/qMMe5cm2NO9iZW2ahPv/ynt0='; }
  })();
  let usageQsigDiscoveryPromise = null;
  async function discoverLiveUsageQuerySig() {
    if (usageQsigDiscoveryPromise) return usageQsigDiscoveryPromise;
    usageQsigDiscoveryPromise = (async () => {
      try {
        const urls = [];
        for (const s of document.querySelectorAll('script[src]')) {
          if (/gstatic\.com|boq-bard-web|gemini\.google\.com/.test(s.src)) urls.push(s.src);
        }
        const htmlResp = await fetch('/u/0/app', {
          credentials: 'include',
          redirect: 'manual',
          signal: AbortSignal.timeout(12000),
        });
        if (htmlResp.ok) {
          const h = await htmlResp.text();
          for (const m of h.matchAll(/https:\/\/www\.gstatic\.com\/[^"'\s<>]+\.js/g)) urls.push(m[0]);
        }
        for (const src of [...new Set(urls)].slice(0, 24)) {
          try {
            const r = await fetch(src, { signal: AbortSignal.timeout(10000) });
            if (!r.ok) continue;
            const body = await r.text();
            const idx = body.indexOf('includeUsageLimits');
            if (idx < 0) continue;
            const win = body.slice(Math.max(0, idx - 600), Math.min(body.length, idx + 600));
            const m = win.match(/["']([A-Za-z0-9+/]{32,64}={0,2})["']/);
            if (m && m[1]) {
              USAGE_QUERY_SIG = m[1];
              try { localStorage.setItem('__zedUsageQsig_v1', m[1]); } catch (_) {}
              return m[1];
            }
          } catch (_) {}
        }
      } catch (_) {}
      return null;
    })();
    const found = await usageQsigDiscoveryPromise;
    usageQsigDiscoveryPromise = null;
    return found;
  }
  const USAGE_QUERY_VARS = JSON.stringify({
    includeUsageLimits: true,
    g1Request: {},
    workspaceRequest: {},
  });
  const STORAGE_KEY = 'zed_fleet_panel_v2';
  const XSRF_CACHE_KEY = '__zedAcctCtxCache_v1';
  const XSRF_TTL_MS = 4 * 60 * 60 * 1000;

  const APPROVAL_TAIL_RE =
    /are\s+you\s+sure\s+you\s+want\s+to\s+proceed\s+with\s+this\s+action\?|googleusercontent\.com\/action_card_content\//i;
  const RESUME_TAIL_RE =
    /(?:(?:reply|send|say)\s+(?:(?:with\s+)?a\s+(?:\w+\s+){0,2})?[\*"']*(?:to\s+)?(?:continue|resume)[\*"']*|(?:from|on)\s+(?:the|this|your)\s+persisted\s+workspace|send\s+a\s+(?:short|quick|brief)?\s*follow-?up|reply\s+with\s+a\s+(?:short|quick|brief)?\s*(?:prompt|message)|wake\s+the\s+sandbox|once\s+the\s+(?:sandbox|environment)\s+(?:is\s+back|resets)|rebooting\s+your\s+workspace|waking\s+your\s+environment|recreating\s+your\s+session\s+environment|sandbox\s+infrastructure\s+failure|spotting\s+system\s+storage\s+limits|valid\s+sandbox\s+alternatives|sandbox\s+vm\s+entered\s+a\s+stopped\s+state|resume\s+directly\s+from|pick\s+up\s+(?:right|immediately|directly)\s+from|fresh\s+sandbox\s+session|recreated\)\s+and\s+I\s+will|(?:package|deliver|surface|present|output)\s+(?:the\s+downloadable\s+)?`?[A-Za-z0-9._-]*\.zip`?\s*(?:\(|\.$|$|archive|containing)|into\s+the\s+downloadable\s+`?[A-Za-z0-9._-]*\.zip`?|`?[A-Za-z0-9._-]+\.zip`?\s+packaging|restarting\s+your\s+session\s+to\s+resume|final\s+`?\.zip`?\s+packaging|gemini\s+can['’]?t\s+respond\s+right\s+now|try\s+again\s+later\.?)/i;
  const ALLOW_BTN_RE = /^(?:confirm|allow|allow once|proceed|yes,?\s*proceed|approve|continue|run)$/i;
  const DENY_CTX_RE =
    /connect these google apps|google workspace|google drive|gmail|calendar|keep|tasks|youtube|hand\s+off\s+tasks\s+to\s+gemini/i;
  const HANDOFF_CTX_RE = /hand\s+off\s+tasks\s+to\s+gemini/i;

  const PROJECT_HEADER_RE = /^\s*#\s*Project:\s*([A-Za-z0-9][A-Za-z0-9._-]{0,31})\b/i;

  function extractProjectFromText(text) {
    if (!text) return null;
    const lines = String(text).split(/\r?\n/).slice(0, 5);
    for (const line of lines) {
      const s = line.trim();
      if (!s) continue;
      const m = s.match(PROJECT_HEADER_RE);
      return m ? m[1] : null;
    }
    return null;
  }

  function slotKeyFor(acct, convId, name) {
    const cid = convId ? String(convId).replace(/^c_/, '') : '';
    return cid ? `${Number(acct)}:${cid}` : `${Number(acct)}:free:${String(name || 'slot')}`;
  }

  function projectBadgeStyle(proj) {
    let h = 0;
    const s = String(proj || '');
    for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) % 360;
    return {
      background: `hsl(${h}, 48%, 17%)`,
      color: `hsl(${h}, 85%, 78%)`,
      borderColor: `hsl(${h}, 55%, 36%)`,
    };
  }

  function el(tag, props, ...children) {
    const node = document.createElement(tag);
    if (props) {
      for (const [k, v] of Object.entries(props)) {
        if (v === undefined || v === null || v === false) continue;
        if (k === 'className') node.className = v;
        else if (k === 'text') node.textContent = String(v);
        else if (k === 'style' && typeof v === 'object') Object.assign(node.style, v);
        else if (k.startsWith('on') && typeof v === 'function') {
          node.addEventListener(k.slice(2).toLowerCase(), v);
        } else if (
          k === 'checked' ||
          k === 'disabled' ||
          k === 'value' ||
          k === 'placeholder' ||
          k === 'title' ||
          k === 'type'
        ) {
          node[k] = v;
        } else {
          node.setAttribute(k, String(v));
        }
      }
    }
    for (const ch of children.flat()) {
      if (ch === undefined || ch === null || ch === false) continue;
      node.appendChild(
        typeof ch === 'string' || typeof ch === 'number' ? document.createTextNode(String(ch)) : ch
      );
    }
    return node;
  }

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function fmtDur(secs) {
    if (secs === null || secs === undefined || !Number.isFinite(secs) || secs < 0) return '—';
    const s = Math.floor(secs);
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}m`;
    const h = Math.floor(m / 60);
    if (h < 48) return `${h}h ${m % 60}m`;
    const d = Math.floor(h / 24);
    return `${d}d ${h % 24}h`;
  }

  function fmtReset(iso) {
    if (!iso) return '';
    const ms = Date.parse(iso);
    if (!Number.isFinite(ms)) return '';
    const diffSec = (ms - Date.now()) / 1000;
    if (diffSec <= 0) return 'now';
    return fmtDur(diffSec);
  }

  function fmtPctShort(v) {
    if (v === null || v === undefined || !Number.isFinite(Number(v))) return '—';
    const p = Number(v) * 100;
    if (p === 0) return '0%';
    if (p < 1) return `${p.toFixed(1)}%`;
    return `${Math.round(p)}%`;
  }

  function sleep(ms) {
    return new Promise((r) => window.setTimeout(r, ms));
  }
