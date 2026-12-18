(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Printcalc = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const DEFAULTS = Object.freeze({
    enlarge: Object.freeze({
      oldTime: '12',
      oldMag: '5',
      newMag: '8',
      oldAperture: '8',
      newAperture: '11',
    }),
    local: Object.freeze({
      method: 'burn',
      baseTime: '12',
      stops: '1',
    }),
    strip: Object.freeze({
      shortest: '4',
      longest: '32',
      strips: '7',
    }),
  });

  const RULES = {
    oldTime: { label: '旧曝光时间', unit: '秒', min: 0.1, max: 7200 },
    oldMag: { label: '旧放大倍率', unit: '倍', min: 0.1, max: 40 },
    newMag: { label: '新放大倍率', unit: '倍', min: 0.1, max: 40 },
    oldAperture: { label: '旧光圈', unit: '', min: 0.7, max: 128 },
    newAperture: { label: '新光圈', unit: '', min: 0.7, max: 128 },
    baseTime: { label: '基准曝光时间', unit: '秒', min: 0.1, max: 7200 },
    stops: { label: '局部调整档数', unit: '档', min: 0.1, max: 5 },
    shortest: { label: '最短曝光时间', unit: '秒', min: 0.1, max: 3600 },
    longest: { label: '最长曝光时间', unit: '秒', min: 0.2, max: 7200 },
    strips: { label: '格数', unit: '格', min: 2, max: 12, integer: true },
  };

  function parseNumber(value) {
    const text = String(value == null ? '' : value).trim();
    if (!/^(?:\d+(?:\.\d+)?|\.\d+)$/.test(text)) return null;
    const number = Number(text);
    return Number.isFinite(number) ? number : null;
  }

  function readFields(values, keys) {
    const data = {};
    const issues = [];
    for (const key of keys) {
      const rule = RULES[key];
      const number = parseNumber(values[key]);
      if (
        number === null ||
        number < rule.min ||
        number > rule.max ||
        (rule.integer && !Number.isInteger(number))
      ) {
        const range = `${rule.min}–${rule.max}`;
        issues.push({
          field: key,
          message: rule.integer
            ? `请输入 ${range} 之间的整数${rule.label}。`
            : `请填写${rule.label}（${range}${rule.unit ? ' ' + rule.unit : ''}）。`,
        });
      } else {
        data[key] = number;
      }
    }
    return { data, issues };
  }

  function calculateEnlarge(values) {
    const { data, issues } = readFields(values, [
      'oldTime',
      'oldMag',
      'newMag',
      'oldAperture',
      'newAperture',
    ]);
    if (issues.length) return { ok: false, errors: issues };

    const magnificationFactor = Math.pow((data.newMag + 1) / (data.oldMag + 1), 2);
    const apertureFactor = Math.pow(data.newAperture / data.oldAperture, 2);
    const totalFactor = magnificationFactor * apertureFactor;
    return {
      ok: true,
      errors: [],
      ...data,
      magnificationFactor,
      apertureFactor,
      totalFactor,
      stopsDelta: Math.log2(totalFactor),
      resultTime: data.oldTime * totalFactor,
    };
  }

  function calculateLocal(values) {
    const method = values.method === 'dodge' ? 'dodge' : values.method === 'burn' ? 'burn' : null;
    const { data, issues } = readFields(values, ['baseTime', 'stops']);
    const errors = [...issues];
    if (method === null) {
      errors.unshift({ field: 'method', message: '请选择加光或减光。' });
    }
    if (errors.length) return { ok: false, errors };

    const factor = Math.pow(2, data.stops);
    const retainedFraction = 1 / factor;
    const extraTime = data.baseTime * (factor - 1);
    const dodgeTime = data.baseTime * (1 - retainedFraction);
    const localExposure = method === 'burn'
      ? data.baseTime * factor
      : data.baseTime * retainedFraction;
    return {
      ok: true,
      errors: [],
      method,
      ...data,
      factor,
      retainedFraction,
      extraTime,
      dodgeTime,
      localExposure,
      totalTime: method === 'burn' ? data.baseTime + extraTime : data.baseTime,
    };
  }

  function calculateStrip(values) {
    const { data, issues } = readFields(values, ['shortest', 'longest', 'strips']);
    const errors = [...issues];
    if (
      Number.isFinite(data.shortest) &&
      Number.isFinite(data.longest) &&
      data.longest <= data.shortest
    ) {
      errors.push({
        field: 'longest',
        message: '最长曝光必须大于最短曝光，才能形成递增的测试梯度。',
      });
    }
    if (errors.length) return { ok: false, errors };

    const count = data.strips;
    const ratio = data.longest / data.shortest;
    const spanStops = Math.log2(ratio);
    const stepStops = spanStops / (count - 1);
    const rows = [];
    for (let index = 0; index < count; index += 1) {
      let exposure;
      if (index === 0) exposure = data.shortest;
      else if (index === count - 1) exposure = data.longest;
      else exposure = data.shortest * Math.pow(ratio, index / (count - 1));
      const revealAt = index === count - 1 ? 0 : Math.max(0, data.longest - exposure);
      rows.push({
        number: index + 1,
        exposure,
        revealAt,
        stepFromPrevious: index === 0 ? 0 : exposure - rows[index - 1].exposure,
      });
    }
    return {
      ok: true,
      errors: [],
      ...data,
      spanStops,
      stepStops,
      rows,
    };
  }

  return {
    DEFAULTS,
    RULES,
    parseNumber,
    calculateEnlarge,
    calculateLocal,
    calculateStrip,
  };
});
