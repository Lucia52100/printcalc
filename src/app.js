(function () {
  'use strict';

  const F = globalThis.Printcalc;
  if (!F) return;

  const STORAGE_KEY = 'printcalc:workspace:v1';
  const MODES = ['enlarge', 'local', 'strip'];
  const MODE_LABELS = { enlarge: '放大曝光', local: '局部加减光', strip: '测试条' };
  const MODE_FUNCTIONS = {
    enlarge: F.calculateEnlarge,
    local: F.calculateLocal,
    strip: F.calculateStrip,
  };
  const FIELDS = {
    enlarge: ['oldTime', 'oldMag', 'newMag', 'oldAperture', 'newAperture'],
    local: ['baseTime', 'stops'],
    strip: ['shortest', 'longest', 'strips'],
  };
  let state;
  let storageAvailable = true;
  let toastTimer = null;
  let lastReset = null;
  let introReturnFocus = null;
  const latestResults = {};

  function byId(id) { return document.getElementById(id); }
  function fieldsOf(mode) { return byId(`${mode}-form`).elements; }
  function freshDefaults() {
    return {
      mode: 'enlarge',
      enlarge: { ...F.DEFAULTS.enlarge },
      local: { ...F.DEFAULTS.local },
      strip: { ...F.DEFAULTS.strip },
    };
  }

  function fmt(value, maxDecimals = 3) {
    if (!Number.isFinite(value)) return '—';
    const formatted = new Intl.NumberFormat('en-US', {
      useGrouping: true,
      maximumFractionDigits: maxDecimals,
    }).format(value);
    // A valid positive exposure can be far below the requested number of
    // decimals. Keep it visible as a significant value instead of printing 0.
    if (value !== 0 && Number(formatted.replace(/,/g, '')) === 0) {
      return value.toExponential(3);
    }
    return formatted;
  }
  function fixed(value, places) {
    if (!Number.isFinite(value)) return '—';
    return new Intl.NumberFormat('en-US', {
      useGrouping: true,
      minimumFractionDigits: places,
      maximumFractionDigits: places,
    }).format(value);
  }
  function headline(value) {
    if (!Number.isFinite(value)) return '—';
    const magnitude = Math.abs(value);
    if (magnitude >= 1000) return fmt(value, magnitude >= 10000 ? 0 : 1);
    if (magnitude >= 1) return fixed(value, 2);
    if (magnitude >= 0.001) return fixed(value, 3);
    return fmt(value, 6);
  }
  function signed(value, decimals = 2) {
    if (Math.abs(value) < 1e-10) return '±0';
    return `${value > 0 ? '+' : '−'}${fmt(Math.abs(value), decimals)}`;
  }

  function restoreState() {
    const fresh = freshDefaults();
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return fresh;
      const saved = JSON.parse(raw);
      if (!saved || typeof saved !== 'object') return fresh;
      if (MODES.includes(saved.mode)) fresh.mode = saved.mode;
      for (const mode of MODES) {
        const bucket = saved[mode];
        if (!bucket || typeof bucket !== 'object') continue;
        for (const key of FIELDS[mode]) {
          if (typeof bucket[key] === 'string') fresh[mode][key] = bucket[key].slice(0, 32);
        }
      }
      if (saved.local && ['burn', 'dodge'].includes(saved.local.method)) {
        fresh.local.method = saved.local.method;
      }
      return fresh;
    } catch (_) {
      storageAvailable = false;
      return fresh;
    }
  }

  function saveState() {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      storageAvailable = true;
    } catch (_) {
      storageAvailable = false;
    }
    byId('save-cue-text').textContent = storageAvailable
      ? '已自动保存在本机'
      : '本机存储不可用，本次仍可计算';
  }

  function readMode(mode) {
    const elements = fieldsOf(mode);
    const data = {};
    for (const key of FIELDS[mode]) {
      data[key] = String(elements.namedItem(key).value ?? '').trim();
    }
    if (mode === 'local') {
      const selected = elements.namedItem('method');
      data.method = selected && selected.value ? selected.value : '';
    }
    return data;
  }

  function writeMode(mode, values) {
    const elements = fieldsOf(mode);
    for (const key of FIELDS[mode]) {
      elements.namedItem(key).value = values[key];
    }
    if (mode === 'local') {
      const value = values.method === 'dodge' ? 'dodge' : 'burn';
      for (const radio of byId('local-form').querySelectorAll('input[name="method"]')) {
        radio.checked = radio.value === value;
      }
    }
  }

  function clearErrors(mode) {
    const form = byId(`${mode}-form`);
    for (const control of form.querySelectorAll('[aria-invalid]')) {
      control.removeAttribute('aria-invalid');
    }
    for (const holder of form.querySelectorAll('.is-invalid')) holder.classList.remove('is-invalid');
    for (const error of form.querySelectorAll('[data-error-for]')) error.textContent = '';
  }

  function showErrors(mode, errors) {
    const form = byId(`${mode}-form`);
    for (const issue of errors) {
      const controls = [...form.querySelectorAll(`[name="${issue.field}"]`)];
      for (const control of controls) {
        control.setAttribute('aria-invalid', 'true');
        const holder = control.closest('.field, .method-field');
        if (holder) holder.classList.add('is-invalid');
      }
      const error = byId(`${mode}-${issue.field}-error`);
      if (error) error.textContent = issue.message;
    }
  }

  function setValidity(mode, valid, errors) {
    const invalid = byId(`${mode}-invalid`);
    const result = byId(`${mode}-result`);
    const issues = byId(`${mode}-issues`);
    invalid.hidden = valid;
    result.hidden = !valid;
    issues.replaceChildren();
    if (!valid) {
      for (const issue of errors) {
        const item = document.createElement('li');
        item.textContent = issue.message;
        issues.appendChild(item);
      }
    }
    document.querySelector(`[data-copy="${mode}"]`).disabled = !valid;
  }

  function setText(id, text) {
    const node = byId(id);
    if (node) node.textContent = text;
  }
  // Working strings are built from validated numbers only. Even so, the
  // emphasis is applied by building text nodes instead of injecting markup.
  function appendRich(parent, text) {
    let bold = null;
    for (const part of text.split(/(<\/?b>)/)) {
      if (part === '<b>') {
        bold = document.createElement('b');
        parent.appendChild(bold);
      } else if (part === '</b>') {
        bold = null;
      } else if (part !== '') {
        (bold || parent).appendChild(document.createTextNode(part));
      }
    }
  }
  function setList(id, entries) {
    const list = byId(id);
    const items = entries.map((entry) => {
      const item = document.createElement('li');
      const span = document.createElement('span');
      appendRich(span, entry);
      item.appendChild(span);
      return item;
    });
    list.replaceChildren(...items);
  }

  function renderEnlarge(r) {
    setText('enlarge-context', `从 ${fmt(r.oldMag)}×、f/${fmt(r.oldAperture)} 改到 ${fmt(r.newMag)}×、f/${fmt(r.newAperture)} · 旧曝光 ${fmt(r.oldTime)} 秒`);
    setText('enlarge-headline', headline(r.resultTime));
    const direction = r.stopsDelta >= 0 ? '多' : '少';
    setText('enlarge-deck',
      Math.abs(r.stopsDelta) < 0.005
        ? '倍率与光圈合起来没有改变总进光量，曝光时间保持不变。'
        : `比旧曝光${direction}约 ${fmt(Math.abs(r.stopsDelta), 2)} 档，新片需要 ${fmt(r.totalFactor, 3)} 倍于旧记录的曝光时间。`);
    setText('enlarge-old-badge', `${fmt(r.oldTime)} s`);
    setText('enlarge-factor-badge', `${fmt(r.totalFactor, 3)}×`);
    setText('enlarge-new-badge', `${fmt(r.resultTime, 2)} s`);
    setText('enlarge-mag-factor', `${fmt(r.magnificationFactor, 4)}×`);
    setText('enlarge-ap-factor', `${fmt(r.apertureFactor, 4)}×`);
    setText('enlarge-total-factor', `${fmt(r.totalFactor, 4)}×`);
    setText('enlarge-stops', `相当于 ${signed(r.stopsDelta, 3)} 档`);
    setList('enlarge-steps', [
      `放大补偿：((<b>${fmt(r.newMag)}</b> + 1) ÷ (<b>${fmt(r.oldMag)}</b> + 1))² = <b>${fmt(r.magnificationFactor, 4)}×</b>`,
      `光圈补偿：(<b>${fmt(r.newAperture)}</b> ÷ <b>${fmt(r.oldAperture)}</b>)² = <b>${fmt(r.apertureFactor, 4)}×</b>`,
      `总曝光系数：${fmt(r.magnificationFactor, 4)} × ${fmt(r.apertureFactor, 4)} = <b>${fmt(r.totalFactor, 4)}×</b>`,
      `新曝光：<b>${fmt(r.oldTime)}</b> 秒 × ${fmt(r.totalFactor, 4)} = <b>${fmt(r.resultTime, 4)} 秒</b>，取 ${headline(r.resultTime)} 秒。`,
    ]);
  }

  function renderLocal(r) {
    const isBurn = r.method === 'burn';
    const visual = document.querySelector('.local-visual');
    visual.classList.toggle('is-dodge', !isBurn);
    setText('local-context', `局部${isBurn ? '加光' : '减光'} ${isBurn ? '+' : '−'}${fmt(r.stops)} 档 · 整张基准 ${fmt(r.baseTime)} 秒`);
    setText('local-caption', isBurn ? '建议局部补充曝光' : '建议局部遮挡时间');
    setText('local-headline', headline(isBurn ? r.extraTime : r.dodgeTime));
    setText('local-deck', isBurn
      ? `局部最终获得基准的 ${fmt(r.factor, 3)} 倍曝光；整张相纸的操作总时间为 ${fmt(r.totalTime, 3)} 秒。`
      : `遮挡后，局部保留基准的 ${fmt(r.retainedFraction, 3)} 倍曝光；整张相纸的基准时间保持 ${fmt(r.baseTime, 3)} 秒。`);

    const max = Math.max(r.baseTime, r.totalTime);
    const baseBar = byId('local-bar-base');
    const accentBar = byId('local-bar-accent');
    baseBar.style.width = `${(r.baseTime / max) * 100}%`;
    accentBar.style.width = `${((isBurn ? r.extraTime : r.dodgeTime) / max) * 100}%`;
    setText('local-base-label', `${fmt(r.baseTime)} s`);
    setText('local-accent-label', isBurn ? '额外加光' : '遮住时间');
    setText('local-accent-value', `${fmt(isBurn ? r.extraTime : r.dodgeTime)} s`);
    setText('local-axis-max', `${fmt(max)} s`);

    if (isBurn) {
      setText('local-m1-label', '光量倍数');
      setText('local-m1-value', `×${fmt(r.factor, 3)}`);
      setText('local-m1-note', `2^${fmt(r.stops)}`);
      setText('local-m2-label', '新增时间');
      setText('local-m2-value', `${fmt(r.extraTime, 3)} 秒`);
      setText('local-m2-note', '只补在这一块');
      setText('local-m3-label', '整张总操作时间');
      setText('local-m3-value', `${fmt(r.totalTime, 3)} 秒`);
      setText('local-m3-note', `基准 + 局部新增`);
      setText('local-note', '加光是在整张基准曝光之后，只给这块额外补光；上面的“总操作时间”已包含补光。若改用其它顺序或同时遮挡，请重新定义基准。纸基、手影边缘和光源角度都会改变过渡，建议先做一条试条。');
      setList('local-steps', [
        `目标光量倍率：2^${fmt(r.stops)} = <b>${fmt(r.factor, 3)}×</b>`,
        `需要多给的时间：${fmt(r.baseTime)} 秒 × (${fmt(r.factor, 3)} − 1) = <b>${fmt(r.extraTime, 3)} 秒</b>`,
        `整张的操作总时间：${fmt(r.baseTime)} + ${fmt(r.extraTime, 3)} = <b>${fmt(r.totalTime, 3)} 秒</b>`,
        `局部最终曝光：${fmt(r.baseTime)} × ${fmt(r.factor, 3)} = <b>${fmt(r.localExposure, 3)} 秒</b>`,
      ]);
    } else {
      setText('local-m1-label', '局部保留光量');
      setText('local-m1-value', `×${fmt(r.retainedFraction, 3)}`);
      setText('local-m1-note', `2^(−${fmt(r.stops)})`);
      setText('local-m2-label', '遮光时间');
      setText('local-m2-value', `${fmt(r.dodgeTime, 3)} 秒`);
      setText('local-m2-note', `占基准的 ${fmt((r.dodgeTime / r.baseTime) * 100, 1)}%`);
      setText('local-m3-label', '局部有效曝光');
      setText('local-m3-value', `${fmt(r.localExposure, 3)} 秒`);
      setText('local-m3-note', `基准 ${fmt(r.baseTime)} × ${fmt(r.retainedFraction, 3)}`);
      setText('local-note', '减光按“遮挡时完全不透光”估算：在整张基准曝光内，累计遮住这一块。若工具挡不严或漏光，有效曝光会高于估值，需要更长的遮挡时间并通过试条确认。整张的基准时间不必改变。');
      setList('local-steps', [
        `想留下的光量：2^(−${fmt(r.stops)}) = <b>${fmt(r.retainedFraction, 3)}×</b>`,
        `需要遮住的比例：1 − ${fmt(r.retainedFraction, 3)} = <b>${fmt(1 - r.retainedFraction, 3)}</b>`,
        `累计遮光时间：${fmt(r.baseTime)} 秒 × ${fmt(1 - r.retainedFraction, 3)} = <b>${fmt(r.dodgeTime, 3)} 秒</b>`,
        `这块最终曝光：${fmt(r.baseTime)} × ${fmt(r.retainedFraction, 3)} = <b>${fmt(r.localExposure, 3)} 秒</b>`,
      ]);
    }
  }

  function secondsLabel(value) {
    const safe = Math.max(0, value);
    const [whole, fraction] = fixed(safe, 3).split('.');
    return `${whole.padStart(2, '0')}.${fraction}s`;
  }

  function renderStrip(r) {
    setText('strip-context', `${fmt(r.shortest)} → ${fmt(r.longest)} 秒 · ${r.strips} 格 · 一张相纸的曝光梯度`);
    setText('strip-headline', fixed(r.stepStops, 3));
    setText('strip-deck', `跨 ${fmt(r.spanStops, 3)} 档的梯度，把相纸分成 ${r.strips} 条并全部遮住。0 秒先揭开第 ${r.strips} 格，之后按表依次揭开，直到 ${fmt(r.longest)} 秒结束。`);
    setText('strip-min', `${fmt(r.shortest, 3)} 秒`);
    setText('strip-max', `${fmt(r.longest, 3)} 秒`);
    setText('strip-span', `${fmt(r.spanStops, 3)} 档`);
    setText('strip-ratio', `曝光比 ${fmt(r.longest / r.shortest, 3)}×`);

    const chronological = [...r.rows].reverse();
    const rowNodes = chronological.map((row) => {
      const level = r.rows.length === 1
        ? 1
        : Math.round(1 + ((row.number - 1) / (r.rows.length - 1)) * 11);
      const node = document.createElement('div');
      node.className = 'strip-row';
      node.dataset.stripNumber = String(row.number);
      const time = document.createElement('span');
      time.className = 'strip-time';
      time.textContent = secondsLabel(row.revealAt);
      const detail = document.createElement('span');
      detail.className = 'strip-detail';
      const title = document.createElement('strong');
      title.textContent = `揭开第 ${row.number} 格`;
      const exposure = document.createElement('small');
      exposure.textContent = `目标曝光 ${fixed(row.exposure, 3)} 秒`;
      detail.append(title, exposure);
      const shade = document.createElement('span');
      shade.className = `strip-shade shade-${level}`;
      shade.setAttribute('aria-hidden', 'true');
      node.append(time, detail, shade);
      return node;
    });
    byId('strip-rows').replaceChildren(...rowNodes);
    setText('strip-finish', `t = ${secondsLabel(r.longest)} · 结束曝光，取出相纸`);
    const perStep = Math.pow(r.longest / r.shortest, 1 / (r.strips - 1));
    setList('strip-steps', [
      `整段跨度：log₂(${fmt(r.longest)} ÷ ${fmt(r.shortest)}) = <b>${fmt(r.spanStops, 3)} 档</b>`,
      `每格档距：${fmt(r.spanStops, 3)} ÷ (${r.strips} − 1) = <b>${fixed(r.stepStops, 3)} 档</b>`,
      `曝光序列从 ${fmt(r.shortest)} 秒起，每格 × ${fmt(perStep, 4)}，直到 ${fmt(r.longest)} 秒。`,
      `揭开时刻：最长曝光 ${fmt(r.longest)} 秒 − 该格目标曝光。先在 t = 0 揭开最久的一格。`,
    ]);
  }

  function updatePresets(mode, data) {
    if (mode === 'local') {
      const current = F.parseNumber(data.stops);
      for (const chip of document.querySelectorAll('[data-local-stops]')) {
        chip.setAttribute('aria-pressed', String(F.parseNumber(chip.dataset.localStops) === current));
      }
    } else if (mode === 'strip') {
      for (const chip of document.querySelectorAll('[data-strip-short]')) {
        const same = F.parseNumber(data.shortest) === F.parseNumber(chip.dataset.stripShort)
          && F.parseNumber(data.longest) === F.parseNumber(chip.dataset.stripLong)
          && F.parseNumber(data.strips) === F.parseNumber(chip.dataset.stripCount);
        chip.setAttribute('aria-pressed', String(same));
      }
    }
  }

  function updateMode(mode) {
    const data = readMode(mode);
    state[mode] = data;
    const result = MODE_FUNCTIONS[mode](data);
    latestResults[mode] = result;
    clearErrors(mode);
    if (!result.ok) {
      showErrors(mode, result.errors);
      setValidity(mode, false, result.errors);
    } else {
      setValidity(mode, true, []);
      if (mode === 'enlarge') renderEnlarge(result);
      else if (mode === 'local') renderLocal(result);
      else renderStrip(result);
    }
    updatePresets(mode, data);
    updateDock(mode, result);
    saveState();
  }

  function updateDock(mode, result) {
    if (mode !== state.mode) return;
    const dock = byId('proof-dock');
    const label = byId('dock-label');
    const value = byId('dock-value');
    const unit = byId('dock-unit');
    const link = byId('dock-link');
    if (!dock || !label || !value || !unit || !link || !result) return;
    dock.dataset.mode = mode;
    let reading = '';
    let readingUnit = '';
    if (!result.ok) {
      label.textContent = '输入待修正';
      value.textContent = '—';
      unit.textContent = '';
      link.href = `#${mode}-invalid`;
      link.textContent = '看输入提示 ↓';
      return;
    }
    if (mode === 'enlarge') {
      label.textContent = '建议新曝光';
      reading = headline(result.resultTime);
      readingUnit = '秒';
    } else if (mode === 'local') {
      const isBurn = result.method === 'burn';
      label.textContent = isBurn ? '建议局部加光' : '建议局部遮挡';
      reading = headline(isBurn ? result.extraTime : result.dodgeTime);
      readingUnit = '秒';
    } else {
      label.textContent = '每格档距';
      reading = fixed(result.stepStops, 3);
      readingUnit = '档 / 格';
    }
    value.textContent = reading;
    unit.textContent = readingUnit;
    link.href = `#${mode}-result`;
    const arrow = document.createElement('span');
    arrow.setAttribute('aria-hidden', 'true');
    arrow.textContent = '↓';
    link.replaceChildren(document.createTextNode('看完整推算 '), arrow);
  }

  function activateMode(mode, options = {}) {
    if (!MODES.includes(mode)) return;
    state.mode = mode;
    for (const button of document.querySelectorAll('[role="tab"]')) {
      const active = button.dataset.mode === mode;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-selected', String(active));
      button.tabIndex = active ? 0 : -1;
    }
    for (const item of MODES) byId(`panel-${item}`).hidden = item !== mode;
    updateDock(mode, latestResults[mode]);
    if (options.save !== false) saveState();
    if (options.focus) {
      const button = document.querySelector(`[role="tab"][data-mode="${mode}"]`);
      if (button) button.focus();
    }
  }

  function introFocusable() {
    const dialog = byId('intro-dialog');
    return [...dialog.querySelectorAll('button, a[href], [tabindex]:not([tabindex="-1"])')]
      .filter((node) => !node.hidden && node.getClientRects().length > 0);
  }

  function openIntro() {
    const dialog = byId('intro-dialog');
    if (!dialog || dialog.open) return;
    introReturnFocus = byId('intro-trigger');
    byId('intro-trigger').setAttribute('aria-expanded', 'true');
    document.documentElement.classList.add('intro-open');
    document.body.classList.add('intro-open');
    dialog.showModal();
    const scroller = dialog.querySelector('.intro-scroll');
    if (scroller) scroller.scrollTop = 0;
    const close = byId('intro-close');
    if (close) close.focus();
  }

  function closeIntro() {
    const dialog = byId('intro-dialog');
    if (dialog && dialog.open) dialog.close();
  }

  function initIntro() {
    const dialog = byId('intro-dialog');
    const trigger = byId('intro-trigger');
    const close = byId('intro-close');
    if (!dialog || !trigger || !close) return;
    trigger.addEventListener('click', openIntro);
    close.addEventListener('click', closeIntro);
    // A click on the dialog element itself is a click on its backdrop;
    // clicks inside .intro-sheet keep the dialog as a non-target ancestor.
    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) closeIntro();
    });
    dialog.addEventListener('cancel', (event) => {
      event.preventDefault();
      closeIntro();
    });
    dialog.addEventListener('close', () => {
      document.documentElement.classList.remove('intro-open');
      document.body.classList.remove('intro-open');
      trigger.setAttribute('aria-expanded', 'false');
      const target = introReturnFocus && introReturnFocus.isConnected ? introReturnFocus : trigger;
      introReturnFocus = null;
      if (target && typeof target.focus === 'function') target.focus();
    });
    dialog.addEventListener('keydown', (event) => {
      if (event.key !== 'Tab') return;
      const focusable = introFocusable();
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const current = document.activeElement;
      if (event.shiftKey && (current === first || !dialog.contains(current))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (current === last || !dialog.contains(current))) {
        event.preventDefault();
        first.focus();
      }
    });
  }

  function hideToast() {
    if (toastTimer) window.clearTimeout(toastTimer);
    toastTimer = null;
    byId('toast').hidden = true;
    const action = byId('toast-action');
    action.hidden = true;
    action.onclick = null;
  }

  function showToast(message, options = {}) {
    if (toastTimer) window.clearTimeout(toastTimer);
    setText('toast-text', message);
    const action = byId('toast-action');
    if (options.label && typeof options.run === 'function') {
      action.textContent = options.label;
      action.hidden = false;
      action.onclick = () => {
        hideToast();
        options.run();
      };
    } else {
      action.hidden = true;
      action.onclick = null;
    }
    byId('toast').hidden = false;
    toastTimer = window.setTimeout(hideToast, options.label ? 7000 : 3800);
  }

  function resetMode(mode) {
    const snapshot = JSON.parse(JSON.stringify(readMode(mode)));
    writeMode(mode, { ...F.DEFAULTS[mode] });
    updateMode(mode);
    lastReset = { mode, snapshot };
    showToast(`已恢复${MODE_LABELS[mode]}默认值。`, {
      label: '撤销',
      run: () => {
        if (!lastReset || lastReset.mode !== mode) return;
        writeMode(mode, lastReset.snapshot);
        lastReset = null;
        updateMode(mode);
        showToast('已撤销，恢复刚才的数值。');
      },
    });
  }

  function summaryEnlarge(r) {
    return [
      '印相尺 PrintCalc · 放大曝光单',
      `旧记录：${fmt(r.oldTime)} 秒 · ${fmt(r.oldMag)}× · f/${fmt(r.oldAperture)}`,
      `新设置：${fmt(r.newMag)}× · f/${fmt(r.newAperture)}`,
      `放大补偿：${fmt(r.magnificationFactor, 4)}×；光圈补偿：${fmt(r.apertureFactor, 4)}×`,
      `总曝光系数：${fmt(r.totalFactor, 4)}×（${signed(r.stopsDelta, 3)} 档）`,
      `建议新曝光：${headline(r.resultTime)} 秒（精算 ${fmt(r.resultTime, 4)} 秒）`,
      '提示：按薄透镜与点光源近似；大幅换倍率或换镜头后先做试条。',
      '来自 印相尺 PrintCalc · 离线暗房曝光计算工具',
    ].join('\n');
  }

  function summaryLocal(r) {
    const isBurn = r.method === 'burn';
    return [
      '印相尺 PrintCalc · 局部曝光单',
      `${isBurn ? '加光 BURN' : '减光 DODGE'} ${isBurn ? '+' : '−'}${fmt(r.stops)} 档 · 基准曝光 ${fmt(r.baseTime)} 秒`,
      isBurn
        ? `额外加光：${fmt(r.extraTime, 3)} 秒；整张总操作时间：${fmt(r.totalTime, 3)} 秒`
        : `累计遮光：${fmt(r.dodgeTime, 3)} 秒；整张基准仍为 ${fmt(r.baseTime, 3)} 秒`,
      `局部最终曝光：${fmt(r.localExposure, 3)} 秒（基准的 ${fmt(isBurn ? r.factor : r.retainedFraction, 3)} 倍）`,
      isBurn
        ? '操作：整张完成基准曝光后，再只给这一块补上额外时间。'
        : '操作：整张按基准计时，期间只在这一块累计遮光。',
      '提示：手影边缘、工具漏光与纸基会改变过渡，先做试条确认。',
      '来自 印相尺 PrintCalc · 离线暗房曝光计算工具',
    ].join('\n');
  }

  function summaryStrip(r) {
    const lines = [
      '印相尺 PrintCalc · 测试条时刻表',
      `${r.strips} 格 · ${fmt(r.shortest)}–${fmt(r.longest)} 秒 · 跨 ${fmt(r.spanStops, 3)} 档 · 每格 ${fixed(r.stepStops, 3)} 档`,
      '先把相纸分格并全部遮住；t = 0 只揭开最久的一格并开始计时。',
    ];
    for (const row of [...r.rows].reverse()) {
      lines.push(`t = ${secondsLabel(row.revealAt)}  揭开第 ${row.number} 格 → 目标曝光 ${fixed(row.exposure, 3)} 秒`);
    }
    lines.push(`t = ${secondsLabel(r.longest)}  结束曝光，取出相纸。`);
    lines.push('提示：按表依次揭开相邻一格；边缘漏光与格宽不均会影响读数。');
    lines.push('来自 印相尺 PrintCalc · 离线暗房曝光计算工具');
    return lines.join('\n');
  }

  async function copySummary(mode) {
    const data = readMode(mode);
    const result = MODE_FUNCTIONS[mode](data);
    if (!result.ok) {
      showToast('请先修正标出的输入，再复制结果。');
      return;
    }
    const text = mode === 'enlarge'
      ? summaryEnlarge(result)
      : mode === 'local' ? summaryLocal(result) : summaryStrip(result);
    let copied = false;
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch (_) {
      copied = false;
    }
    if (!copied) {
      try {
        const fallback = document.createElement('textarea');
        fallback.value = text;
        fallback.setAttribute('readonly', '');
        fallback.className = 'clipboard-fallback';
        byId('panel-' + mode).appendChild(fallback);
        fallback.select();
        copied = document.execCommand('copy');
        fallback.remove();
      } catch (_) {
        copied = false;
      }
    }
    showToast(copied
      ? `已复制${MODE_LABELS[mode]}结果`
      : '没能写入剪贴板，请在结果单上手动选择文字再复制。');
  }

  function init() {
    state = restoreState();
    for (const mode of MODES) {
      writeMode(mode, state[mode]);
      updateMode(mode);
    }
    activateMode(state.mode, { save: false });
    saveState();

    for (const mode of MODES) {
      const form = byId(`${mode}-form`);
      form.addEventListener('submit', (event) => event.preventDefault());
      form.addEventListener('input', () => updateMode(mode));
      form.addEventListener('change', () => updateMode(mode));
    }
    for (const button of document.querySelectorAll('[role="tab"]')) {
      button.addEventListener('click', () => activateMode(button.dataset.mode));
      button.addEventListener('keydown', (event) => {
        const index = MODES.indexOf(button.dataset.mode);
        let next = null;
        if (event.key === 'ArrowRight') next = MODES[(index + 1) % MODES.length];
        else if (event.key === 'ArrowLeft') next = MODES[(index - 1 + MODES.length) % MODES.length];
        else if (event.key === 'Home') next = MODES[0];
        else if (event.key === 'End') next = MODES[MODES.length - 1];
        if (next !== null) {
          event.preventDefault();
          activateMode(next, { focus: true });
        }
      });
    }
    for (const button of document.querySelectorAll('[data-reset]')) {
      button.addEventListener('click', () => resetMode(button.dataset.reset));
    }
    for (const chip of document.querySelectorAll('[data-local-stops]')) {
      chip.addEventListener('click', () => {
        byId('local-stops').value = chip.dataset.localStops;
        updateMode('local');
      });
    }
    for (const chip of document.querySelectorAll('[data-strip-short]')) {
      chip.addEventListener('click', () => {
        byId('strip-shortest').value = chip.dataset.stripShort;
        byId('strip-longest').value = chip.dataset.stripLong;
        byId('strip-strips').value = chip.dataset.stripCount;
        updateMode('strip');
      });
    }
    for (const button of document.querySelectorAll('[data-copy]')) {
      button.addEventListener('click', () => { copySummary(button.dataset.copy); });
    }
    initIntro();

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('./sw.js').catch(() => {
        // The calculator remains complete offline without installation support.
      });
    }
  }

  init();
})();
