"""Browser-side JavaScript helper fragments executed inside the attached ``gemini.google.com`` tab.

Keeping these same-origin GraphQL & ``batchexecute`` transport snippets isolated from Python
business logic eliminates inline-JS sprawl while preserving zero-minified-symbol operation and
automatic persisted-query signature healing.
"""

from __future__ import annotations

DEFAULT_GQL_SIGS = {
    "graphqlSubscriptionChatTransportSubscription": "2/TuqDNXXqnYeYeh6SWK6QD+owxLqW6rLKrsaI/YPcUrY=",
    "graphqlSubscriptionChatTransportStopMutation": "2/JhL8GIbdRGuC0vQBPDR5QO8bf0j8tbEVB0TOzsiOOFU=",
    "SavedConversationPageQuery": "2/LMLpXt9Plf5XO4SZRSSJyXKABuQmXGIPvCB6K5Bb91E=",
    "useModelPreferenceMutationMutation": "2/XYxmSxFeZgKMh2zJPBJl8f7iRaphxaHJk7xpXlk8IIM=",
    "ChatLayoutSurfaceBootstrapQuery": "2/Y5KNGiBon8k8KuszLa/F18U51B7Px/FSuxoRQ4CgpRc=",
    "useDeleteConversationMutation": "2/tdJ4zFa8opZfTfpdLPEa9x9Vwqp+aFSZ7H8xsdLhj84=",
}

GQL_HELPER_JS = r"""
  window.__zedGqlXsrf = window.__zedGqlXsrf || {};
  window.__zedGqlSigs = window.__zedGqlSigs || (() => {
    try {
      const s = sessionStorage.getItem('__zedGqlSigs_v1');
      if (s) return JSON.parse(s);
    } catch (_) {}
    return {};
  })();
  const DEFAULT_GQL_SIGS = {
    graphqlSubscriptionChatTransportSubscription: '2/TuqDNXXqnYeYeh6SWK6QD+owxLqW6rLKrsaI/YPcUrY=',
    graphqlSubscriptionChatTransportStopMutation: '2/JhL8GIbdRGuC0vQBPDR5QO8bf0j8tbEVB0TOzsiOOFU=',
    SavedConversationPageQuery: '2/LMLpXt9Plf5XO4SZRSSJyXKABuQmXGIPvCB6K5Bb91E=',
    useModelPreferenceMutationMutation: '2/XYxmSxFeZgKMh2zJPBJl8f7iRaphxaHJk7xpXlk8IIM=',
    ChatLayoutSurfaceBootstrapQuery: '2/Y5KNGiBon8k8KuszLa/F18U51B7Px/FSuxoRQ4CgpRc=',
    useDeleteConversationMutation: '2/tdJ4zFa8opZfTfpdLPEa9x9Vwqp+aFSZ7H8xsdLhj84=',
  };
  function getGqlSig(opName) {
    return window.__zedGqlSigs[opName] || DEFAULT_GQL_SIGS[opName] || null;
  }
  async function discoverGqlSig(opName) {
    const esc = opName.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const re1 = new RegExp('id:\\s*[`"\'](2/[^`"\']+)[`"\'][\\s\\S]{0,220}name:\\s*[`"\']' + esc + '[`"\']');
    const re2 = new RegExp('name:\\s*[`"\']' + esc + '[`"\'][\\s\\S]{0,220}id:\\s*[`"\'](2/[^`"\']+)[`"\']');
    const urls = new Set();
    try {
      for (const e of performance.getEntriesByType('resource')) {
        if (e.name && /\.js(\?|$)/.test(e.name) && e.name.includes('gstatic.com')) urls.add(e.name);
      }
      for (const s of document.querySelectorAll('script[src]')) {
        if (s.src && s.src.includes('gstatic.com')) urls.add(s.src);
      }
    } catch (_) {}
    const checked = new Set();
    const queue = [...urls];
    let scanned = 0;
    while (queue.length > 0 && scanned < 60) {
      const u = queue.shift();
      if (!u || checked.has(u)) continue;
      checked.add(u);
      scanned++;
      try {
        const resp = await fetch(u, { signal: AbortSignal.timeout(10000) });
        if (!resp.ok) continue;
        const txt = await resp.text();
        const m = txt.match(re1) || txt.match(re2);
        if (m) {
          window.__zedGqlSigs[opName] = m[1];
          try { sessionStorage.setItem('__zedGqlSigs_v1', JSON.stringify(window.__zedGqlSigs)); } catch (_) {}
          return m[1];
        }
        if (scanned <= 12) {
          const base = u.slice(0, u.lastIndexOf('/') + 1);
          for (const cm of txt.matchAll(/\.\/((?:graphqlSubscriptionChatTransport|SavedConversationSurface|ChatLayoutSurface|shared-[0-9a-f]+|chat-[A-Za-z0-9_-]+|app-core-[A-Za-z0-9_-]+)[A-Za-z0-9_-]*\.js)/g)) {
            const nu = base + cm[1];
            if (!checked.has(nu)) queue.push(nu);
          }
        }
      } catch (_) {}
    }
    return DEFAULT_GQL_SIGS[opName] || null;
  }
  async function getGqlXsrf(acct, force = false) {
    const c = window.__zedGqlXsrf[acct];
    if (!force && c?.tok && (Date.now() - c.ts) < 600000) return c.tok;
    const resp = await fetch(`/u/${acct}/_/BardChatUi/graphql/xsrfToken`, {
      credentials: 'same-origin',
      redirect: 'manual',
      signal: AbortSignal.timeout(12000),
    });
    if (resp.type === 'opaqueredirect') throw new Error('SORRY_REDIRECT');
    const tok = (await resp.text()).trim();
    if (!tok) throw new Error(`empty_xsrf_u${acct}`);
    window.__zedGqlXsrf[acct] = { tok, ts: Date.now() };
    return tok;
  }
  async function gqlExecuteQuery(acct, opName, variables) {
    let sig = getGqlSig(opName);
    let xsrf = await getGqlXsrf(acct, false);
    for (let attempt = 0; attempt < 2; attempt++) {
      const resp = await fetch(`/u/${acct}/_/BardChatUi/graphql/schemas/GEMINI_WEB_GRAPHQL/executeQuery`, {
        method: 'POST',
        credentials: 'same-origin',
        redirect: 'manual',
        headers: {
          'Accept': 'application/json',
          'Content-Type': 'application/json',
          'X-Framework-XSRF-Token': xsrf,
        },
        body: JSON.stringify({ querySignature: sig, variables }),
        signal: AbortSignal.timeout(15000),
      });
      if (resp.type === 'opaqueredirect') throw new Error('SORRY_REDIRECT');
      if (resp.status === 429) throw new Error('HTTP_429');
      if (resp.status === 503) throw new Error('HTTP_503');
      if ((resp.status === 400 || resp.status === 403) && attempt === 0) {
        xsrf = await getGqlXsrf(acct, true);
        continue;
      }
      const txt = await resp.text();
      let parsed = null;
      try { parsed = JSON.parse(txt.replace(/^\)\]\}'\s*/, '')); } catch (_) {}
      const body = Array.isArray(parsed) ? parsed[0] : parsed;
      const errMsg = JSON.stringify(body?.errors || '');
      if (attempt === 0 && /persisted|signature|unknown query/i.test(errMsg)) {
        const fresh = await discoverGqlSig(opName);
        if (fresh && fresh !== sig) { sig = fresh; continue; }
      }
      return { status: resp.status, ok: resp.ok, body, raw: txt.slice(0, 600) };
    }
    return { status: 0, ok: false, body: null, raw: 'retry_exhausted' };
  }
  function resolveModelAndEffort(modelStr, effortStr) {
    const m = String(modelStr || '4 Neon').trim().toLowerCase();
    let modeCategory = 'MODE_CATEGORY_PRO';
    let modeCategoryEnum = 3;
    if (m.includes('carbon') || m.includes('ultra')) {
      modeCategory = 'MODE_CATEGORY_ULTRA';
      modeCategoryEnum = 8;
    } else if (m.includes('hydrogen') || m.includes('fast')) {
      modeCategory = 'MODE_CATEGORY_FAST';
      modeCategoryEnum = 1;
    } else if (m.includes('auto') || m.includes('lite')) {
      modeCategory = 'MODE_CATEGORY_FLASH_LITE';
      modeCategoryEnum = 6;
    }
    const e = String(effortStr || 'high').trim().toLowerCase();
    // THINKING_LEVEL_DEEP_THINK is silently clamped down to THINKING_LEVEL_STANDARD (Low)
    // by Google's server on MODE_CATEGORY_PRO (4 Neon), so 'xhigh'/'high'/'extended'/'max'
    // all map cleanly to THINKING_LEVEL_EXTENDED (enum 2 -> server-verified "Neon High").
    let thinkingLevel = 'THINKING_LEVEL_EXTENDED';
    let thinkingLevelEnum = 2;
    if (e === 'medium' || e === 'med') {
      thinkingLevel = 'THINKING_LEVEL_MEDIUM';
      thinkingLevelEnum = 4;
    } else if (e === 'low' || e === 'standard') {
      thinkingLevel = 'THINKING_LEVEL_STANDARD';
      thinkingLevelEnum = 1;
    }
    return { modeCategory, modeCategoryEnum, thinkingLevel, thinkingLevelEnum };
  }
  function encodeBardAppMetadataBin(modeCategoryEnum, thinkingLevelEnum, buildLabel, tz) {
    const out = [];
    const pushVarint = (n) => {
      let v = n >>> 0;
      while (v > 0x7f) { out.push((v & 0x7f) | 0x80); v >>>= 7; }
      out.push(v);
    };
    const pushFieldVarint = (num, val) => { pushVarint((num << 3) | 0); pushVarint(val); };
    const enc = new TextEncoder();
    const pushFieldBytes = (num, bytes) => {
      pushVarint((num << 3) | 2);
      pushVarint(bytes.length);
      for (const b of bytes) out.push(b);
    };
    const makeVarintField = (num, val) => {
      const a = [];
      let t = (num << 3) | 0;
      while (t > 0x7f) { a.push((t & 0x7f) | 0x80); t >>>= 7; }
      a.push(t);
      let v = val >>> 0;
      while (v > 0x7f) { a.push((v & 0x7f) | 0x80); v >>>= 7; }
      a.push(v);
      return a;
    };
    const makeBytesField = (num, bytes) => {
      const a = [];
      let t = (num << 3) | 2;
      while (t > 0x7f) { a.push((t & 0x7f) | 0x80); t >>>= 7; }
      a.push(t);
      let l = bytes.length >>> 0;
      while (l > 0x7f) { a.push((l & 0x7f) | 0x80); l >>>= 7; }
      a.push(l);
      for (const b of bytes) a.push(b);
      return a;
    };
    pushFieldVarint(1, 1);
    pushFieldBytes(7, enc.encode('en'));
    pushFieldBytes(9, new Uint8Array([4, 33, 22, 5, 6, 8, 16, 19, 20, 38, 41, 50]));
    pushFieldVarint(15, modeCategoryEnum);
    pushFieldVarint(16, thinkingLevelEnum);
    const uuid = (crypto?.randomUUID ? crypto.randomUUID().toUpperCase() : '6C6593B8-3B86-4FC2-8747-1CEAEE5335F1');
    pushFieldBytes(17, enc.encode(uuid));
    const bl = buildLabel || window.WIZ_global_data?.cfb2h || 'boq_gemini-web-uiserver_20261217.05_p0';
    const f18_5 = makeVarintField(1, 3);
    const f18 = [...makeBytesField(1, enc.encode(bl)), ...makeBytesField(5, f18_5)];
    pushFieldBytes(18, new Uint8Array(f18));
    const tzName = tz || (Intl?.DateTimeFormat?.()?.resolvedOptions?.()?.timeZone) || 'America/Denver';
    pushFieldBytes(28, enc.encode(tzName));
    const f29 = [...makeVarintField(1, 1), ...makeVarintField(5, 1)];
    pushFieldBytes(29, new Uint8Array(f29));
    let bin = '';
    for (const b of out) bin += String.fromCharCode(b);
    return btoa(bin).replace(/=+$/, '');
  }
  async function gqlSendTaskTurn({ acct, convId, text, model, effort, isConfirmation, attachments }) {
    const cfg = resolveModelAndEffort(model, effort);
    let sig = getGqlSig('graphqlSubscriptionChatTransportSubscription');
    let xsrf = await getGqlXsrf(acct, false);
    const metaBin = encodeBardAppMetadataBin(cfg.modeCategoryEnum, cfg.thinkingLevelEnum);
    const queryObj = { text };
    if (Array.isArray(attachments) && attachments.length > 0) {
      queryObj.attachments = attachments;
    }
    const reqObj = {
      interfaceLocale: { languageCode: 'en' },
      enableTokenStreaming: true,
      disableQuiz: false,
      clientCapabilities: [
        'AST',
        'SIMPLIFIED_CONVERSATION_TURN_CONTRACT',
        'MULTI_MODE_PICKER',
        'UPDATE_ACTION_ROW_OPTIONS',
        'REMY_CONFIRMATION_BOOKING_CARD',
      ],
      requestedModeCategory: cfg.modeCategory,
      requestedThinkingLevel: cfg.thinkingLevel,
      smartModelSelectionEnabled: false,
      isFirstRequestAfterManualPickerOverride: true,
      userSelectedFeatureMode: 'FEATURE_MODE_REMY',
      isAgentChat: true,
      query: queryObj,
    };
    if (convId) {
      reqObj.conversationContinuationIdentifiers = { conversationId: convId.startsWith('c_') ? convId : ('c_' + convId) };
    }
    if (isConfirmation) {
      reqObj.isConfirmationResponse = true;
    }
    for (let attempt = 0; attempt < 2; attempt++) {
      const ctrl = new AbortController();
      const hardTimer = setTimeout(() => ctrl.abort(), 20000);
      try {
        const resp = await fetch(`/u/${acct}/_/BardChatUi/graphql/schemas/GEMINI_WEB_GRAPHQL/executeSubscription`, {
          method: 'POST',
          credentials: 'same-origin',
          redirect: 'manual',
          headers: {
            'x-goog-ext-525001261-bin': metaBin,
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'X-Framework-XSRF-Token': xsrf,
          },
          body: JSON.stringify({
            querySignature: sig,
            variables: { input: { request: reqObj } },
          }),
          signal: ctrl.signal,
        });
        if (resp.type === 'opaqueredirect') {
          clearTimeout(hardTimer);
          return { ok: false, blocked: 'sorry_redirect' };
        }
        if (resp.status === 429 || resp.status === 503) {
          clearTimeout(hardTimer);
          return { ok: false, status: resp.status, blocked: `http_${resp.status}` };
        }
        if ((resp.status === 400 || resp.status === 403) && attempt === 0) {
          clearTimeout(hardTimer);
          xsrf = await getGqlXsrf(acct, true);
          continue;
        }
        const reader = resp.body.getReader();
        const dec = new TextDecoder();
        let buf = '';
        let chunks = 0;
        let gotRouted = false, gotStreaming = false, gotRunning = false;
        let outConvId = convId ? convId.replace(/^c_/, '') : null;
        let outReqId = null;
        const t0 = Date.now();
        while (Date.now() - t0 < 17000) {
          const { value, done } = await reader.read();
          if (value) {
            chunks++;
            const chunkTxt = dec.decode(value, { stream: true });
            buf += chunkTxt;
            if (chunkTxt.includes('"ROUTED"')) gotRouted = true;
            if (chunkTxt.includes('"STREAMING"')) gotStreaming = true;
            if (chunkTxt.includes('GOAL_STATUS_RUNNING') || chunkTxt.includes('modelThoughtSummary')) gotRunning = true;
            if (!outConvId) {
              const mc = buf.match(/"conversationId"\s*:\s*"c_([0-9a-f]+)"/);
              if (mc) outConvId = mc[1];
            }
            if (!outReqId) {
              const mr = buf.match(/"requestId"\s*:\s*"(r_[0-9a-f]+)"/);
              if (mr) outReqId = mr[1];
            }
          }
          if (done || gotRunning || (gotStreaming && chunks >= 4 && buf.length > 10000)) break;
        }
        try { reader.cancel(); } catch (_) {}
        clearTimeout(hardTimer);
        if (attempt === 0 && /persisted|signature|unknown query/i.test(buf)) {
          const fresh = await discoverGqlSig('graphqlSubscriptionChatTransportSubscription');
          if (fresh && fresh !== sig) { sig = fresh; continue; }
        }
        const hasErrors = /"errors"\s*:\s*\[/.test(buf);
        return {
          ok: resp.ok && !hasErrors && (gotRunning || gotStreaming || gotRouted),
          status: resp.status,
          chunks,
          gotRouted,
          gotStreaming,
          gotRunning,
          convId: outConvId,
          reqId: outReqId,
          requestedModeCategory: cfg.modeCategory,
          requestedThinkingLevel: cfg.thinkingLevel,
          errSnippet: (hasErrors || !(gotRunning || gotStreaming || gotRouted)) ? buf.slice(0, 600) : null,
        };
      } catch (e) {
        clearTimeout(hardTimer);
        return { ok: false, err: String(e) };
      }
    }
    return { ok: false, err: 'retry_exhausted' };
  }
"""

ACCOUNT_CTX_HELPER_JS = r"""
  window.__zedAcctCtx = window.__zedAcctCtx || (() => {
    try {
      const raw = sessionStorage.getItem('__zedAcctCtxCache_v1');
      if (raw) {
        const obj = JSON.parse(raw);
        if (obj && typeof obj === 'object') return obj;
      }
    } catch (_) {}
    return {};
  })();
  function saveAcctCtxCache() {
    try { sessionStorage.setItem('__zedAcctCtxCache_v1', JSON.stringify(window.__zedAcctCtx)); } catch (_) {}
  }
  async function ensureAcctCtx(acct, forceRefresh = false) {
    const cached = window.__zedAcctCtx[acct];
    if (!forceRefresh && cached?.at && (!cached.ts || (Date.now() - cached.ts) < 14400000)) return cached;
    if (acct === 0 && !forceRefresh && window.WIZ_global_data?.SNlM0e) {
      window.__zedAcctCtx[0] = {
        acct: 0,
        at: window.WIZ_global_data.SNlM0e,
        bl: window.WIZ_global_data.cfb2h,
        fsid: window.WIZ_global_data.FdrFJe,
        ts: Date.now(),
      };
      saveAcctCtxCache();
      return window.__zedAcctCtx[0];
    }
    const resp = await fetch(`/u/${acct}/app`, {
      credentials: 'include',
      redirect: 'manual',
      signal: AbortSignal.timeout(12000),
    });
    if (resp.type === 'opaqueredirect') throw new Error('SORRY_REDIRECT');
    const html = await resp.text();
    const mAt = html.match(/"SNlM0e":"([^"]+)"/) || html.match(/"([A-Za-z0-9_-]{20,}:\d{13})"/);
    const mBl = html.match(/"cfb2h":"([^"]+)"/) || html.match(/"(boq_(?:assistant-bard-web-server|gemini-web-uiserver)_[^"]+)"/);
    const mSid = html.match(/"FdrFJe":"([^"]+)"/) || html.match(/"(-?\d{16,20})"/);
    const ctx = {
      acct,
      at: mAt ? mAt[1] : null,
      bl: mBl ? mBl[1] : (window.WIZ_global_data?.cfb2h || null),
      fsid: mSid ? mSid[1] : null,
      httpStatus: resp.status,
      ts: Date.now(),
    };
    if (ctx.at) {
      window.__zedAcctCtx[acct] = ctx;
      saveAcctCtxCache();
    }
    return ctx;
  }

  async function batchRpc(acct, rpcid, innerArr, sourcePath) {
    let ctx = await ensureAcctCtx(acct, false);
    if (!ctx?.at) return { status: 0, err: 'no_at', parsed: null, raw: '' };
    const runOnce = async (c) => {
      const sp = sourcePath || `/u/${acct}/app`;
      const url = `/u/${acct}/_/BardChatUi/data/batchexecute?rpcids=${encodeURIComponent(rpcid)}&source-path=${encodeURIComponent(sp)}&bl=${encodeURIComponent(c.bl)}&f.sid=${encodeURIComponent(c.fsid)}&hl=en&_reqid=${Math.floor(100000 + Math.random() * 800000)}&rt=c`;
      const freq = JSON.stringify([[[rpcid, JSON.stringify(innerArr), null, "generic"]]]);
      const body = `f.req=${encodeURIComponent(freq)}&at=${encodeURIComponent(c.at)}&`;
      const resp = await fetch(url, {
        method: 'POST',
        credentials: 'include',
        redirect: 'manual',
        headers: { 'content-type': 'application/x-www-form-urlencoded;charset=UTF-8' },
        body,
        signal: AbortSignal.timeout(12000),
      });
      if (resp.type === 'opaqueredirect') throw new Error('SORRY_REDIRECT');
      if (resp.status === 429) throw new Error('HTTP_429');
      if (resp.status === 503) throw new Error('HTTP_503');
      const text = await resp.text();
      return { status: resp.status, text };
    };
    let res = await runOnce(ctx);
    if (res.status === 400 || res.status === 401 || res.status === 403) {
      ctx = await ensureAcctCtx(acct, true);
      if (ctx?.at) res = await runOnce(ctx);
    }
    let parsed = null;
    for (const line of res.text.split('\n')) {
      if (line.startsWith('[[')) {
        try {
          for (const entry of JSON.parse(line)) {
            if (Array.isArray(entry) && entry[0] === 'wrb.fr' && entry[1] === rpcid && typeof entry[2] === 'string') {
              parsed = JSON.parse(entry[2]);
            }
          }
        } catch (_) {}
      }
    }
    return { status: res.status, parsed, rawLen: res.text.length, err: res.status >= 400 ? `http_${res.status}` : null };
  }
"""

SCOTTY_UPLOAD_HELPER_JS = r"""
  window.__zedScottyCfg = window.__zedScottyCfg || {};
  async function getScottyConfig(acct, force = false) {
    const cached = window.__zedScottyCfg[acct];
    if (!force && cached?.feed && (Date.now() - cached.ts) < 3600000) return cached;
    let feed = null, privacyContext = null, uploadUrl = null;
    if (acct === 0 && !force && window.WIZ_global_data?.qKIAYe) {
      feed = window.WIZ_global_data.qKIAYe;
      privacyContext = window.WIZ_global_data.Ylro7b || '';
      uploadUrl = window.WIZ_global_data.h1eoVe || 'https://push.clients6.google.com/upload/';
    } else {
      const resp = await fetch(`/u/${acct}/app`, {
        credentials: 'include',
        redirect: 'manual',
        signal: AbortSignal.timeout(12000),
      });
      if (resp.type === 'opaqueredirect') throw new Error('SORRY_REDIRECT');
      if (resp.status === 429) throw new Error('HTTP_429');
      if (resp.status === 503) throw new Error('HTTP_503');
      if (!resp.ok) throw new Error(`scotty_cfg_http_${resp.status}_u${acct}`);
      const html = await resp.text();
      const mFeed = html.match(/"qKIAYe":"([^"]+)"/);
      const mPctx = html.match(/"Ylro7b":"([^"]+)"/);
      const mUrl = html.match(/"h1eoVe":"([^"]+)"/);
      if (acct === 0) {
        feed = mFeed ? mFeed[1] : (window.WIZ_global_data?.qKIAYe || null);
        privacyContext = mPctx ? mPctx[1] : (window.WIZ_global_data?.Ylro7b || '');
      } else {
        feed = mFeed ? mFeed[1] : null;
        privacyContext = mPctx ? mPctx[1] : '';
      }
      uploadUrl = mUrl ? mUrl[1].replace(/\\u002F/gi, '/') : 'https://push.clients6.google.com/upload/';
    }
    if (!feed) throw new Error(`missing_scotty_feed_u${acct}`);
    if (!/^https:\/\//i.test(uploadUrl)) uploadUrl = 'https://push.clients6.google.com/upload/';
    if (acct > 0 && !/[?&]authuser=/i.test(uploadUrl)) {
      uploadUrl += (uploadUrl.includes('?') ? '&' : '?') + `authuser=${acct}`;
    }
    const cfg = { acct, feed, privacyContext, tenant: 'bard-storage', uploadUrl, ts: Date.now() };
    window.__zedScottyCfg[acct] = cfg;
    return cfg;
  }

  async function scottyStartSession({ acct, totalBytes, mimeType }) {
    const cfg = await getScottyConfig(acct, false);
    const headers = {
      'X-Goog-Upload-Command': 'start',
      'X-Goog-Upload-Protocol': 'resumable',
      'X-Goog-Upload-Header-Content-Length': String(totalBytes),
      'X-Goog-Upload-Header-Content-Type': mimeType || 'application/octet-stream',
      'Push-ID': cfg.feed,
      'X-Tenant-Id': cfg.tenant,
    };
    if (cfg.privacyContext) headers['X-Client-Pctx'] = cfg.privacyContext;
    const resp = await fetch(cfg.uploadUrl, {
      method: 'POST',
      headers,
      credentials: 'include',
      redirect: 'manual',
      signal: AbortSignal.timeout(20000),
    });
    if (resp.type === 'opaqueredirect') {
      return { ok: false, blocked: 'sorry_redirect' };
    }
    if (resp.status === 429 || resp.status === 503) {
      return { ok: false, status: resp.status, blocked: `http_${resp.status}` };
    }
    if (!resp.ok) {
      return { ok: false, status: resp.status, body: (await resp.text()).slice(0, 400) };
    }
    const sessionUrl = resp.headers.get('X-Goog-Upload-URL') || resp.headers.get('Location') || cfg.uploadUrl;
    return { ok: true, status: resp.status, sessionUrl };
  }

  async function scottyUploadChunk({ sessionUrl, offset, b64Chunk, isFinal }) {
    const bin = atob(b64Chunk);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const resp = await fetch(sessionUrl, {
      method: 'POST',
      headers: {
        'X-Goog-Upload-Command': isFinal ? 'upload, finalize' : 'upload',
        'X-Goog-Upload-Offset': String(offset),
      },
      body: bytes,
      credentials: 'include',
      redirect: 'manual',
      signal: AbortSignal.timeout(45000),
    });
    if (resp.type === 'opaqueredirect') {
      return { ok: false, blocked: 'sorry_redirect' };
    }
    if (resp.status === 429 || resp.status === 503) {
      return { ok: false, status: resp.status, blocked: `http_${resp.status}` };
    }
    const txt = await resp.text();
    if (!resp.ok) {
      return { ok: false, status: resp.status, body: txt.slice(0, 400) };
    }
    let blobId = resp.headers.get('X-Goog-Upload-Header-Blob-Id')
      || resp.headers.get('X-Goog-Upload-Header-Scotty-Blob-Id')
      || null;
    if (!blobId && isFinal) {
      try {
        const j = JSON.parse(txt);
        blobId = j.blobId || j.scottyBlobId || j.blob_ref || j.blobRef || j.id || null;
      } catch (_) {
        const trimmed = txt.trim();
        if (trimmed && !trimmed.startsWith('<')) blobId = trimmed;
      }
    }
    return {
      ok: true,
      status: resp.status,
      uploadStatus: resp.headers.get('X-Goog-Upload-Status') || null,
      blobId,
      bodyPreview: txt.slice(0, 200),
    };
  }
"""
