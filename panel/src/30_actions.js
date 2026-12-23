  // =========================================================================
  // 7. Legitimate Single-Runner Action Engine
  //    (Provision New Worker + convId Capture, Auto-Approve Confirmation)
  // =========================================================================
  function queryAllDeep(doc, sel) {
    const out = [];
    const walk = (root) => {
      if (!root || !root.querySelectorAll) return;
      for (const node of root.querySelectorAll(sel)) out.push(node);
      for (const node of root.querySelectorAll('*')) {
        if (node.shadowRoot) walk(node.shadowRoot);
      }
    };
    walk(doc);
    return out;
  }

  function cleanBtnText(btn) {
    const clone = btn.cloneNode(true);
    for (const rm of clone.querySelectorAll('mat-icon, [aria-hidden="true"], svg')) rm.remove();
    return (clone.innerText || clone.textContent || '').replace(/\s+/g, ' ').trim();
  }

  function isBtnVisible(btn) {
    const r = btn.getBoundingClientRect();
    return (r.width > 0 || r.height > 0) && !btn.disabled && btn.getAttribute('aria-disabled') !== 'true';
  }

  function dismissBenignDialogsIn(doc) {
    for (const dlg of queryAllDeep(doc, 'mat-dialog-container, [role="dialog"], [role="alertdialog"]')) {
      const dt = (dlg.innerText || '').replace(/\s+/g, ' ');
      const btns = [...dlg.querySelectorAll('button, [role="button"]')];
      if (/hand\s+off\s+tasks\s+to\s+gemini/i.test(dt)) {
        const b = btns.find((x) => isBtnVisible(x) && /no\s+thank\s*you|no\s+thanks|not\s+now|dismiss/i.test(cleanBtnText(x)));
        if (b) b.click();
      } else if (/connect these google apps|google workspace|google drive/i.test(dt)) {
        const b = btns.find((x) => isBtnVisible(x) && /don.?t connect|not now|no\s+thank(?:s|\s+you)|cancel/i.test(cleanBtnText(x)));
        if (b) b.click();
      } else if (/time for a break|try a short break|get the most out of gemini/i.test(dt)) {
        const b = btns.find((x) => isBtnVisible(x) && /got it|dismiss|close|ok/i.test(cleanBtnText(x)));
        if (b) b.click();
      }
    }
  }

  async function waitRunnerReady(win, acct, targetPathPrefix, timeoutMs = 28000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (win.closed) return { ok: false, error: 'runner_closed' };
      try {
        const host = win.location.hostname;
        const path = win.location.pathname;
        if (host.includes('google.com') && path.startsWith('/sorry')) {
          triggerCaptchaGate(acct, 'RUNNER_SORRY_PAGE', win);
          return { ok: false, captcha: true };
        }
        if (host === 'gemini.google.com' && win.document.readyState === 'complete') {
          const txt = (win.document.body?.innerText || '').slice(0, 2000);
          if (/unusual traffic from your computer network|i'm not a robot/i.test(txt)) {
            triggerCaptchaGate(acct, 'RUNNER_CAPTCHA_BODY', win);
            return { ok: false, captcha: true };
          }
          const ed = queryAllDeep(win.document, 'div[contenteditable="true"], rich-textarea .ql-editor, textarea').find(
            isBtnVisible
          );
          if (win.WIZ_global_data?.SNlM0e && ed && path.startsWith(targetPathPrefix)) {
            acctCtxCache[acct] = {
              acct,
              at: win.WIZ_global_data.SNlM0e,
              bl: win.WIZ_global_data.cfb2h,
              fsid: win.WIZ_global_data.FdrFJe,
              email: win.WIZ_global_data.oPEP7c || acctCtxCache[acct]?.email || null,
              gaiaId: win.WIZ_global_data.W3Yyqf || acctCtxCache[acct]?.gaiaId || null,
              ts: Date.now(),
            };
            saveAcctCtxCache();
            return { ok: true, path };
          }
        }
      } catch (_) {
        if (Date.now() > deadline - 16000) {
          triggerCaptchaGate(acct, 'RUNNER_CROSS_ORIGIN_REDIRECT', win);
          return { ok: false, captcha: true };
        }
      }
      await sleep(700);
    }
    return { ok: false, error: 'runner_ready_timeout' };
  }

  function enqueueAction(action, fromUserGesture = false) {
    const dup = state.actionQueue.find(
      (a) => a.type === action.type && a.acct === action.acct && (a.convId || '') === (action.convId || '') && action.type !== 'PROVISION_WORKER'
    );
    if (dup) {
      if (fromUserGesture) drainActionQueue(true);
      return;
    }
    state.actionQueue.push({
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
      createdTs: Date.now(),
      ...action,
    });
    renderTopBar();
    drainActionQueue(fromUserGesture);
  }

  const PANEL_GQL_SIGS = {
    graphqlSubscriptionChatTransportSubscription: '2/TuqDNXXqnYeYeh6SWK6QD+owxLqW6rLKrsaI/YPcUrY=',
    SavedConversationPageQuery: '2/LMLpXt9Plf5XO4SZRSSJyXKABuQmXGIPvCB6K5Bb91E=',
  };
  const panelGqlXsrf = {};
  async function panelGetXsrf(acct, force = false) {
    const c = panelGqlXsrf[acct];
    if (!force && c?.tok && Date.now() - c.ts < 600000) return c.tok;
    const r = await fetch(`/u/${acct}/_/BardChatUi/graphql/xsrfToken`, {
      credentials: 'same-origin',
      redirect: 'manual',
      signal: AbortSignal.timeout(12000),
    });
    if (r.type === 'opaqueredirect') throw new Error('SORRY_REDIRECT');
    const tok = (await r.text()).trim();
    if (!tok) throw new Error(`empty_xsrf_u${acct}`);
    panelGqlXsrf[acct] = { tok, ts: Date.now() };
    return tok;
  }
  function panelEncodeBardMetaBin(modeCategoryEnum = 3, thinkingLevelEnum = 2) {
    const out = [];
    const pushV = (n) => { let v = n >>> 0; while (v > 0x7f) { out.push((v & 0x7f) | 0x80); v >>>= 7; } out.push(v); };
    const pushFV = (num, val) => { pushV((num << 3) | 0); pushV(val); };
    const enc = new TextEncoder();
    const pushFB = (num, bytes) => { pushV((num << 3) | 2); pushV(bytes.length); for (const b of bytes) out.push(b); };
    const mkFV = (num, val) => {
      const a = [];
      let t = (num << 3) | 0; while (t > 0x7f) { a.push((t & 0x7f) | 0x80); t >>>= 7; } a.push(t);
      let v = val >>> 0; while (v > 0x7f) { a.push((v & 0x7f) | 0x80); v >>>= 7; } a.push(v);
      return a;
    };
    const mkFB = (num, bytes) => {
      const a = [];
      let t = (num << 3) | 2; while (t > 0x7f) { a.push((t & 0x7f) | 0x80); t >>>= 7; } a.push(t);
      let l = bytes.length >>> 0; while (l > 0x7f) { a.push((l & 0x7f) | 0x80); l >>>= 7; } a.push(l);
      for (const b of bytes) a.push(b);
      return a;
    };
    pushFV(1, 1);
    pushFB(7, enc.encode('en'));
    pushFB(9, new Uint8Array([4, 33, 22, 5, 6, 8, 16, 19, 20, 38, 41, 50]));
    pushFV(15, modeCategoryEnum);
    pushFV(16, thinkingLevelEnum);
    const uuid = crypto?.randomUUID ? crypto.randomUUID().toUpperCase() : '6C6593B8-3B86-4FC2-8747-1CEAEE5335F1';
    pushFB(17, enc.encode(uuid));
    const bl = window.WIZ_global_data?.cfb2h || 'boq_gemini-web-uiserver_20261217.05_p0';
    pushFB(18, new Uint8Array([...mkFB(1, enc.encode(bl)), ...mkFB(5, mkFV(1, 3))]));
    const tz = Intl?.DateTimeFormat?.()?.resolvedOptions?.()?.timeZone || 'America/Denver';
    pushFB(28, enc.encode(tz));
    pushFB(29, new Uint8Array([...mkFV(1, 1), ...mkFV(5, 1)]));
    let bin = '';
    for (const b of out) bin += String.fromCharCode(b);
    return btoa(bin).replace(/=+$/, '');
  }
  async function panelGqlQuery(acct, opName, variables) {
    const sig = window.__zedGqlSigs?.[opName] || PANEL_GQL_SIGS[opName];
    let xsrf = await panelGetXsrf(acct, false);
    for (let attempt = 0; attempt < 2; attempt++) {
      const r = await fetch(`/u/${acct}/_/BardChatUi/graphql/schemas/GEMINI_WEB_GRAPHQL/executeQuery`, {
        method: 'POST', credentials: 'same-origin', redirect: 'manual',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json', 'X-Framework-XSRF-Token': xsrf },
        body: JSON.stringify({ querySignature: sig, variables }),
        signal: AbortSignal.timeout(15000),
      });
      if (r.type === 'opaqueredirect') throw new Error('SORRY_REDIRECT');
      if ((r.status === 400 || r.status === 403) && attempt === 0) { xsrf = await panelGetXsrf(acct, true); continue; }
      const parsed = JSON.parse((await r.text()).replace(/^\)\]\}'\s*/, ''));
      return Array.isArray(parsed) ? parsed[0] : parsed;
    }
    return null;
  }
  async function panelGqlSendTask({ acct, convId, text, isConfirmation = false }) {
    const sig = window.__zedGqlSigs?.graphqlSubscriptionChatTransportSubscription || PANEL_GQL_SIGS.graphqlSubscriptionChatTransportSubscription;
    let xsrf = await panelGetXsrf(acct, false);
    const metaBin = panelEncodeBardMetaBin(3, 2); // MODE_CATEGORY_PRO (4 Neon) + THINKING_LEVEL_EXTENDED (4 Neon High)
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
      requestedModeCategory: 'MODE_CATEGORY_PRO',
      requestedThinkingLevel: 'THINKING_LEVEL_EXTENDED',
      smartModelSelectionEnabled: false,
      isFirstRequestAfterManualPickerOverride: true,
      userSelectedFeatureMode: 'FEATURE_MODE_REMY',
      isAgentChat: true,
      query: { text },
    };
    if (convId) reqObj.conversationContinuationIdentifiers = { conversationId: convId.startsWith('c_') ? convId : `c_${convId}` };
    if (isConfirmation) reqObj.isConfirmationResponse = true;
    for (let attempt = 0; attempt < 2; attempt++) {
      const ctrl = new AbortController();
      const tmr = setTimeout(() => ctrl.abort(), 20000);
      try {
        const r = await fetch(`/u/${acct}/_/BardChatUi/graphql/schemas/GEMINI_WEB_GRAPHQL/executeSubscription`, {
          method: 'POST', credentials: 'same-origin', redirect: 'manual',
          headers: {
            'x-goog-ext-525001261-bin': metaBin,
            Accept: 'application/json',
            'Content-Type': 'application/json',
            'X-Framework-XSRF-Token': xsrf,
          },
          body: JSON.stringify({ querySignature: sig, variables: { input: { request: reqObj } } }),
          signal: ctrl.signal,
        });
        if (r.type === 'opaqueredirect') { clearTimeout(tmr); return { ok: false, blocked: 'SORRY_REDIRECT' }; }
        if ((r.status === 400 || r.status === 403) && attempt === 0) { clearTimeout(tmr); xsrf = await panelGetXsrf(acct, true); continue; }
        const reader = r.body.getReader();
        const dec = new TextDecoder();
        let buf = '', chunks = 0, gotRunning = false, gotStreaming = false, outConvId = convId ? convId.replace(/^c_/, '') : null;
        const t0 = Date.now();
        while (Date.now() - t0 < 17000) {
          const { value, done } = await reader.read();
          if (value) {
            chunks++;
            const txt = dec.decode(value, { stream: true });
            buf += txt;
            if (txt.includes('"STREAMING"')) gotStreaming = true;
            if (txt.includes('GOAL_STATUS_RUNNING') || txt.includes('modelThoughtSummary')) gotRunning = true;
            if (!outConvId) {
              const mc = buf.match(/"conversationId"\s*:\s*"c_([0-9a-f]+)"/);
              if (mc) outConvId = mc[1];
            }
          }
          if (done || gotRunning || (gotStreaming && chunks >= 4 && buf.length > 10000)) break;
        }
        try { reader.cancel(); } catch (_) {}
        clearTimeout(tmr);
        return { ok: r.ok && !/"errors"\s*:\s*\[/.test(buf) && (gotRunning || gotStreaming || !!outConvId), convId: outConvId };
      } catch (e) {
        clearTimeout(tmr);
        return { ok: false, err: String(e) };
      }
    }
    return { ok: false, err: 'retry_exhausted' };
  }

  async function drainActionQueue(fromUserGesture = false) {
    if (state.busy.actionRunning || state.captchaGate.active || state.destroyed) return;
    if (!state.actionQueue.length) return;
    state.busy.actionRunning = true;
    renderTopBar();

    try {
      while (state.actionQueue.length && !state.captchaGate.active && !state.destroyed) {
        const act = state.actionQueue[0];
        const acct = Number(act.acct);

        const prevTs = state.lastAcctActionTs[acct] || 0;
        const waitMs = 4000 - (Date.now() - prevTs);
        if (prevTs > 0 && waitMs > 0) {
          await sleep(waitMs);
        }

        state.busy.currentOp =
          act.type === 'PROVISION_WORKER'
            ? `Provisioning 4 Neon High worker on u/${acct} (API)…`
            : `Approving ${act.name} at 4 Neon High (API)…`;
        renderTopBar();

        try {
          if (act.type === 'APPROVE') {
            const chk = await batchRpc(acct, 'hNvQHb', [`c_${act.convId}`, 1, null, 1, [0], [4], null, 1], `/u/${acct}/app/${act.convId}`);
            const cs = chk.parsed?.[0]?.[0]?.[3]?.[0]?.[0]?.[8];
            if (cs && cs[0] === 1) {
              state.actionQueue.shift();
              continue;
            }
            const q = await panelGqlQuery(acct, 'SavedConversationPageQuery', { conversationId: `c_${act.convId}` });
            const t0 = q?.data?.viewer?.conversationTurns?.edges?.[0]?.node || null;
            let card = null;
            const findCard = (o) => {
              if (!o || typeof o !== 'object' || card) return;
              if (o.remyConfirmationCard && (o.remyConfirmationCard.headerText || o.remyConfirmationCard.groupedPrimaryActions)) {
                card = o.remyConfirmationCard;
                return;
              }
              if (Array.isArray(o)) { for (const v of o) findCard(v); return; }
              for (const v of Object.values(o)) findCard(v);
            };
            findCard(t0?.response);
            const cardTxt = card ? `${card.headerText || ''} ${card.bodyText || ''}` : '';
            if (card && HANDOFF_CTX_RE.test(cardTxt)) {
              const allBtns = [
                ...(card?.groupedSecondaryActions || []),
                ...(card?.secondaryButtons || []),
                ...(card?.groupedPrimaryActions || []),
                ...(card?.primaryButtons || []),
              ];
              const noThanksBtn = allBtns.find((a) => /no\s+thank\s*you|no\s+thanks|not\s+now|dismiss/i.test(String(a?.labelText || '')));
              const declineQuery = noThanksBtn?.action?.userQuery
                ? String(noThanksBtn.action.userQuery)
                : 'No thank you — decline personal assistant handoff and continue my task.';
              const res = await panelGqlSendTask({ acct, convId: act.convId, text: declineQuery, isConfirmation: true });
              state.lastAcctActionTs[acct] = Date.now();
              if (res.blocked) {
                triggerCaptchaGate(acct, `https://gemini.google.com/u/${acct}/app/${act.convId}`, res.blocked);
                break;
              }
              addLog(res.ok ? 'ok' : 'warn', `Auto-declined "Hand off tasks to Gemini" ("${declineQuery}") on ${act.name} (u/${acct}).`);
              if (res.ok) {
                const sObj = state.sessions[`${acct}:${act.convId}`];
                if (sObj) {
                  recordSessionAction(sObj, {
                    action: 'auto_decline_handoff',
                    actor: 'panel',
                    summary: `Auto-declined "Hand off tasks to Gemini" ("${declineQuery}")`,
                    detail: cardTxt.slice(0, 300),
                  });
                  persistState();
                }
                await sleep(2000);
                await pollAllSessions(`${acct}:${act.convId}`);
              }
            } else if (card && DENY_CTX_RE.test(cardTxt)) {
              const secBtns = [
                ...(card?.groupedSecondaryActions || []),
                ...(card?.secondaryButtons || []),
                ...(card?.groupedPrimaryActions || []),
                ...(card?.primaryButtons || []),
              ];
              const denyBtn = secBtns.find((a) => /deny|decline|don'?t\s+(?:allow|connect)|cancel|no\s+thank|not\s+now|dismiss|skip/i.test(String(a?.labelText || '')));
              const denyQuery = denyBtn?.action?.userQuery
                ? String(denyBtn.action.userQuery)
                : 'Deny — do not connect Google Drive or Google Workspace apps; continue the task locally.';
              const res = await panelGqlSendTask({ acct, convId: act.convId, text: denyQuery, isConfirmation: true });
              state.lastAcctActionTs[acct] = Date.now();
              if (res.blocked) {
                triggerCaptchaGate(acct, `https://gemini.google.com/u/${acct}/app/${act.convId}`, res.blocked);
                break;
              }
              addLog(res.ok ? 'warn' : 'err', `Auto-denied Google Drive/Apps connector ("${denyQuery}") on ${act.name} (u/${acct}).`);
              if (res.ok) {
                const sObj = state.sessions[`${acct}:${act.convId}`];
                if (sObj) {
                  recordSessionAction(sObj, {
                    action: 'auto_deny_drive',
                    actor: 'panel',
                    summary: `Auto-denied Google Drive/Apps connector ("${denyQuery}")`,
                    detail: cardTxt.slice(0, 300),
                  });
                  persistState();
                }
                await sleep(2000);
                await pollAllSessions(`${acct}:${act.convId}`);
              }
            } else {
              const btns = [...(card?.groupedPrimaryActions || []), ...(card?.primaryButtons || [])];
              const allowBtn = btns.find((a) => /allow|confirm|proceed|approve|run/i.test(String(a?.labelText || ''))) || btns[0];
              const actionQuery = allowBtn?.action?.userQuery || 'Allow';
              const res = await panelGqlSendTask({ acct, convId: act.convId, text: actionQuery, isConfirmation: true });
              state.lastAcctActionTs[acct] = Date.now();
              if (res.blocked) {
                triggerCaptchaGate(acct, `https://gemini.google.com/u/${acct}/app/${act.convId}`, res.blocked);
                break;
              }
              if (res.ok) {
                addLog('ok', `API-approved "${actionQuery}" on ${act.name} (u/${acct}) @ 4 Neon High.`);
                const sObj = state.sessions[`${acct}:${act.convId}`];
                if (sObj) {
                  recordSessionAction(sObj, {
                    action: 'auto_approve',
                    actor: 'panel',
                    summary: `Auto-approved confirmation ("${actionQuery}")`,
                    detail: cardTxt.slice(0, 300),
                  });
                  persistState();
                }
                await sleep(2000);
                await pollAllSessions(`${acct}:${act.convId}`);
              } else {
                addLog('warn', `API approve failed on ${act.name}: ${res.err || 'unknown'}`);
              }
            }
          } else if (act.type === 'PROVISION_WORKER') {
            const initMsg = 'Ready for task assignment — reply "READY".';
            const res = await panelGqlSendTask({ acct, convId: null, text: initMsg, isConfirmation: false });
            state.lastAcctActionTs[acct] = Date.now();
            if (res.blocked) {
              triggerCaptchaGate(acct, `https://gemini.google.com/u/${acct}/app`, res.blocked);
              break;
            }
            const newConvId = res.convId;
            if (res.ok && newConvId) {
              const existingNames = new Set(acctSessions(acct).map((s) => s.name));
              let idx = 2;
              let label = `u${acct}`;
              while (existingNames.has(label)) {
                label = `u${acct}_${idx}`;
                idx++;
              }
              const key = `${acct}:${newConvId}`;
              state.sessions[key] = {
                acct,
                convId: newConvId,
                name: label,
                title: 'Provisioned worker (4 Neon High)',
                kind: 'IDLE',
                candState: [2],
                respId: null,
                stepCount: 0,
                lastStep: '',
                steps: [],
                respTail: '',
                respFull: '',
                dlUrls: [],
                zipNames: [],
                tsSec: Math.floor(Date.now() / 1000),
                lastChangeTs: Math.floor(Date.now() / 1000),
                firstSeenTs: Math.floor(Date.now() / 1000),
                lastPollTs: 0,
                ackedRespId: null,
                draining: false,
              };
              persistState();
              addLog('ok', `API-provisioned new 4 Neon High worker ${label} on u/${acct} (convId ${newConvId}).`);
              for (let retry = 0; retry < 5; retry++) {
                await sleep(retry === 0 ? 3000 : 2500);
                await pollAllSessions(key);
                const cur = state.sessions[key];
                if (cur?.respId) {
                  if (cur.candState?.[0] === 2) {
                    cur.ackedRespId = cur.respId;
                    cur.kind = 'IDLE';
                    cur.err = null;
                    persistState();
                    renderAll();
                  }
                  break;
                }
              }
              try { syncCh?.postMessage({ type: 'WORKER_PROVISIONED', acct, convId: newConvId, name: label }); } catch (_) {}
            } else {
              addLog('warn', `API provision failed on u/${acct}: ${res.err || 'no_conv_id'}`);
            }
          }
        } catch (err) {
          if (String(err).includes('SORRY_REDIRECT')) {
            triggerCaptchaGate(acct, `https://gemini.google.com/u/${acct}/app`, 'SORRY_REDIRECT');
            break;
          }
          addLog('err', `${act.type} on u/${acct} error: ${err}`);
        }

        state.actionQueue.shift();
        await sleep(500);
      }
    } finally {
      state.busy.actionRunning = false;
      state.busy.currentOp = '';
      renderAll();
    }
  }
