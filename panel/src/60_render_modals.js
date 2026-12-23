  function renderLogs() {
    return preserveScroll(() => {
    clearNode(logPanelEl);
    for (const row of state.logs.slice(0, 60)) {
      logPanelEl.appendChild(
        el(
          'div',
          { className: 'zf-log-row' },
          el('span', { className: 'zf-log-ts', text: row.ts }),
          el('span', { className: `zf-log-${row.level}`, text: row.msg })
        )
      );
    }
    });
  }

  function renderModals() {
    return preserveScroll(() => {
    clearNode(modalLayerEl);

    if (state.captchaGate.active) {
      const overlay = el(
        'div',
        { className: 'zf-overlay' },
        el(
          'div',
          { className: 'zf-modal captcha' },
          el('div', { style: { fontSize: '15px', fontWeight: 700, color: '#f87171' }, text: 'CAPTCHA Verification Required' }),
          el('div', {
            style: { color: '#cbd5e1' },
            text: `Verification triggered on u/${state.captchaGate.acct} (${state.captchaGate.reason}). Polling is paused. Open the challenge window, complete the CAPTCHA, and the Fleet Panel will resume automatically.`,
          }),
          el('div', { style: { fontFamily: 'monospace', fontSize: '11.5px', color: '#93c5fd' }, text: state.captchaGate.url }),
          el(
            'div',
            { style: { display: 'flex', gap: '8px', justifyContent: 'flex-end', marginTop: '4px' } },
            el('button', { className: 'zf-btn primary', text: 'Open CAPTCHA Challenge', onClick: () => openCaptchaPopup() }),
            el('button', { className: 'zf-btn ok', text: 'CAPTCHA Cleared — Resume', onClick: () => clearCaptchaGate() })
          )
        )
      );
      modalLayerEl.appendChild(overlay);
      return;
    }

    if (state.showGapsModal && state.resources) {
      const gaps = Array.isArray(state.resources.setupGaps) ? state.resources.setupGaps : [];
      const overlay = el(
        'div',
        { className: 'zf-overlay', onClick: (e) => { if (e.target === overlay) { state.showGapsModal = false; renderModals(); } } },
        el(
          'div',
          { className: 'zf-modal' },
          el(
            'div',
            { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' } },
            el('div', { style: { fontSize: '14px', fontWeight: 700, color: '#fcd34d' }, text: `Multi-Resource Setup Gaps (${gaps.length})` }),
            el('button', { className: 'zf-btn xs', text: 'Close', onClick: () => { state.showGapsModal = false; renderModals(); } })
          ),
          ...(gaps.length === 0
            ? [el('div', { style: { color: '#6ee7b7', fontSize: '12px' }, text: 'All Ultra accounts are configured across every LLM and Compute resource.' })]
            : gaps.map((g) =>
                el(
                  'div',
                  { className: 'zf-gap-item' },
                  el(
                    'div',
                    { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' } },
                    el('span', { style: { fontSize: '11.5px', fontWeight: 700, color: '#e2e8f0' }, text: `[${g.service || '?'}] ${g.profile ? g.profile + ' — ' : ''}${g.reason || ''}` }),
                    el('button', {
                      className: 'zf-btn xs',
                      text: 'Copy Cmd',
                      onClick: () => {
                        try { navigator.clipboard.writeText(String(g.command || '')); addLog('ok', `Copied login command for ${g.service}${g.profile ? ' ' + g.profile : ''}`); } catch (_) {}
                      },
                    })
                  ),
                  el('pre', { className: 'zf-pre', style: { maxHeight: '72px' }, text: String(g.command || '') }),
                  ...(g.service === 'colab'
                    ? [el('div', { style: { fontSize: '10.5px', color: '#94a3b8', marginTop: '4px' }, text: 'Note: Ignore gcloud\'s harmless "Cannot find a quota project to add to ADC" warning — do not run set-quota-project (Colab uses the consumer colaboratory scope directly).' })]
                    : [])
                )
              ))
        )
      );
      modalLayerEl.appendChild(overlay);
      return;
    }

    if (state.inspectResourceWorker) {
      const w = state.inspectResourceWorker;
      const overlay = el(
        'div',
        { className: 'zf-overlay', onClick: (e) => { if (e.target === overlay) { state.inspectResourceWorker = null; renderModals(); } } },
        el(
          'div',
          { className: 'zf-modal' },
          el(
            'div',
            { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' } },
            el('div', { style: { fontSize: '14px', fontWeight: 700 }, text: `${w.serviceLabel || w.service} · ${w.session || w.name || w.profile} [${w.kind}]` }),
            el('button', { className: 'zf-btn xs', text: 'Close', onClick: () => { state.inspectResourceWorker = null; renderModals(); } })
          ),
          el('div', { style: { fontSize: '11.5px', color: '#94a3b8' }, text: `${w.meta || ''}${w.model ? ' · ' + w.model : ''}${w.shape ? ' · ' + w.shape : ''}` }),
          el('pre', { className: 'zf-pre', text: JSON.stringify(w, null, 2) })
        )
      );
      modalLayerEl.appendChild(overlay);
      return;
    }

    if (state.drawerKey && state.sessions[state.drawerKey]) {
      const s = state.sessions[state.drawerKey];
      const drawerKeySnap = state.drawerKey;
      const displaySteps = Array.isArray(s.steps) ? s.steps.slice() : [];
      const reportedCount = Number(s.stepCount || 0);
      if (s.lastStep && reportedCount > 0) {
        const hasReportedIdx = displaySteps.some((st) => Number(st.idx) === reportedCount);
        const lastRec = displaySteps.length > 0 ? displaySteps[displaySteps.length - 1] : null;
        if (!hasReportedIdx && (!lastRec || lastRec.title !== s.lastStep || reportedCount > Number(lastRec.idx || 0))) {
          displaySteps.push({ idx: reportedCount, title: s.lastStep });
        }
      }
      const totalStepCount = Math.max(reportedCount, displaySteps.length);
      const stepsText = displaySteps.map((st) => `${st.idx}. ${st.title}`).join('\n') || '(no thinking steps recorded)';

      // Merge current turn live state into the worker's chronological history without mutating order
      const curTurnSnap = makeTurnHistoryEntry({
        ...s,
        steps: displaySteps,
        stepCount: totalStepCount,
      });
      const historyList = mergeWorkerHistory(s.history, curTurnSnap ? [curTurnSnap] : []);
      const turnItems = historyList.filter((h) => h.type === 'turn');
      const actionItems = historyList.filter((h) => h.type === 'action');
      const cumulativeSteps = turnItems.reduce(
        (acc, t) => acc + Math.max(Number(t.stepCount || 0), Array.isArray(t.steps) ? t.steps.length : 0),
        0
      );

      const fmtHistTs = (tsSec) => {
        const n = Number(tsSec || 0);
        if (!n) return '—';
        try {
          return new Date(n * 1000).toLocaleTimeString('en-US', { hour12: false });
        } catch (_) {
          return String(n);
        }
      };

      const actionTone = (act) => {
        const a = String(act || '').toLowerCase();
        if (a.includes('manual') || a === 'note') return 'act-manual';
        if (a.includes('resume') || a.includes('continue') || a.includes('backoff') || a.includes('hold')) return 'act-resume';
        if (a.includes('deny') || a.includes('abort') || a.includes('zombie') || a.includes('janitor')) return 'act-danger';
        if (a.includes('approve') || a.includes('download') || a.includes('ack') || a.includes('start') || a.includes('new_worker')) return 'act-approve';
        return '';
      };

      let turnNum = 0;
      const historyNodes = historyList.map((item) => {
        if (item.type === 'action') {
          const tone = actionTone(item.action);
          return el(
            'div',
            { className: `zf-hist-item action ${tone}` },
            el(
              'div',
              { className: 'zf-hist-hdr' },
              el(
                'div',
                { style: { display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' } },
                el('span', { className: `zf-hist-tag ${tone}`, text: `${item.actor || 'system'} · ${item.action || 'action'}` }),
                el('span', { className: 'zf-hist-title', text: item.summary || item.action || 'Action' })
              ),
              el('span', { className: 'zf-hist-ts', text: fmtHistTs(item.ts) })
            ),
            item.detail ? el('div', { className: 'zf-hist-sub', text: item.detail }) : null
          );
        }
        turnNum += 1;
        const isCurrent = Boolean(s.respId && item.respId && String(item.respId) === String(s.respId));
        const tSteps = Array.isArray(item.steps) ? item.steps : [];
        const tCount = Math.max(Number(item.stepCount || 0), tSteps.length);
        const tStepsStr = tSteps.map((st) => `${st.idx}. ${st.title}`).join('\n');
        const tOut = String(item.respFull || item.respTail || '').trim();
        return el(
          'div',
          { className: `zf-hist-item turn${isCurrent ? ' current' : ''}` },
          el(
            'div',
            { className: 'zf-hist-hdr' },
            el(
              'div',
              { style: { display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' } },
              el('span', { className: 'zf-hist-tag', text: isCurrent ? `Turn ${turnNum} · CURRENT` : `Turn ${turnNum}` }),
              el('span', {
                className: 'zf-hist-title',
                text: `${item.respId || '—'} · ${item.kind || 'DONE'} · ${tCount} step${tCount === 1 ? '' : 's'}`,
              }),
              item.zipNames && item.zipNames.length
                ? el('span', { className: 'zf-hist-sub', text: `zips: ${item.zipNames.join(', ')}` })
                : null
            ),
            el('span', { className: 'zf-hist-ts', text: fmtHistTs(item.ts) })
          ),
          item.promptHead
            ? el('div', { className: 'zf-hist-sub', text: `Prompt: ${item.promptHead.replace(/\s+/g, ' ').trim()}` })
            : null,
          tStepsStr
            ? el('pre', { className: 'zf-pre', style: { maxHeight: '150px' }, text: tStepsStr })
            : null,
          tOut
            ? el('pre', { className: 'zf-pre', style: { maxHeight: '110px', color: '#94a3b8' }, text: tOut })
            : null
        );
      });

      const noteInput = el('input', {
        className: 'zf-input',
        placeholder: 'Log manual action (e.g. Manually clicked Continue after VM pause)…',
        style: { flex: '1', minWidth: '220px' },
      });

      const addManualAction = (actTag, defaultSummary) => {
        const txt = String(noteInput.value || '').trim() || defaultSummary;
        recordSessionAction(s, {
          action: actTag,
          actor: 'user',
          summary: txt,
        });
        persistState();
        addLog('info', `Logged ${actTag} on ${s.name}: ${txt}`);
        renderModals();
      };

      const overlay = el(
        'div',
        { className: 'zf-overlay', onClick: (e) => { if (e.target === overlay) { state.drawerKey = null; renderModals(); } } },
        el(
          'div',
          { className: 'zf-modal' },
          el(
            'div',
            { style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' } },
            el('div', { style: { fontSize: '14px', fontWeight: 700 }, text: `${s.name} · u/${s.acct} · ${s.convId}` }),
            el(
              'div',
              { style: { display: 'flex', gap: '6px' } },
              el('button', {
                className: 'zf-btn xs',
                text: 'Refresh History',
                onClick: () => {
                  pollAllSessions(drawerKeySnap).catch(() => {});
                  fetchSessionFullHistory(drawerKeySnap).catch(() => {});
                },
              }),
              el('button', {
                className: 'zf-btn xs',
                text: 'Copy ID',
                onClick: () => { try { navigator.clipboard.writeText(s.convId); addLog('info', `Copied ${s.convId}`); } catch (_) {} },
              }),
              el('button', { className: 'zf-btn xs', text: 'Close', onClick: () => { state.drawerKey = null; renderModals(); } })
            )
          ),
          el('div', {
            style: { fontSize: '11.5px', color: '#94a3b8' },
            text: `Project: ${s.project || 'unnamed'} · State: ${s.kind}${s.draining ? ' (DRAINING)' : ''} · Turns: ${turnItems.length} · Total Steps: ${cumulativeSteps} · Actions: ${actionItems.length} · respId: ${s.respId || '—'} · zips: ${(s.zipNames || []).join(', ') || 'none'}`,
          }),
          el('div', { className: 'zf-section-title', text: `Current Turn Status Updates (${totalStepCount})` }),
          el('pre', { className: 'zf-pre', style: { maxHeight: '160px' }, text: stepsText }),
          el('div', { className: 'zf-section-title', text: 'Current Turn Output' }),
          el('pre', { className: 'zf-pre', style: { maxHeight: '120px' }, text: s.respFull || s.respTail || '(empty)' }),
          el('div', {
            className: 'zf-section-title',
            text: `Worker History & Action Log (${turnItems.length} turn${turnItems.length === 1 ? '' : 's'} · ${actionItems.length} action${actionItems.length === 1 ? '' : 's'})`,
          }),
          el(
            'div',
            { className: 'zf-hist-note-row' },
            noteInput,
            el('button', {
              className: 'zf-btn xs warn',
              text: '+ Manual Resume',
              onClick: () => addManualAction('manual_resume', 'Manually resumed / continued worker'),
            }),
            el('button', {
              className: 'zf-btn xs',
              text: '+ Log Action',
              onClick: () => addManualAction('manual_action', 'Manual operator intervention'),
            })
          ),
          historyNodes.length
            ? el('div', { className: 'zf-hist-list' }, ...historyNodes)
            : el('div', { className: 'zf-hist-sub', text: '(no history recorded yet)' })
        )
      );
      modalLayerEl.appendChild(overlay);
    }
    });
  }
