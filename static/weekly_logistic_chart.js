/* global Chart */
(function () {
  'use strict';

  const payload = window.__WEEKLY_LOGISTIC__;
  if (!payload || !payload.chart) return;

  const c = payload.chart;
  const labels = c.weeks.map(function (w) { return 'W' + w; });
  const ref = payload.production_reference || {};

  function makeBandChart(canvasId, key, refKey, color, label, overlayKey) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const loKey = key + '_ci_lo';
    const hiKey = key + '_ci_hi';
    const data = c[key];
    const lo = c[loKey];
    const hi = c[hiKey];
    const refLine = refKey != null ? ref[refKey] : null;

    const datasets = [
      {
        label: label,
        data: data,
        borderColor: color,
        backgroundColor: color + '33',
        borderWidth: 2.5,
        pointRadius: 4,
        tension: 0.12,
        fill: false,
      },
      {
        label: '95% band (high)',
        data: hi,
        borderColor: 'transparent',
        backgroundColor: 'transparent',
        pointRadius: 0,
        borderWidth: 0,
      },
      {
        label: '95% band (low)',
        data: lo,
        borderColor: 'transparent',
        backgroundColor: color + '22',
        pointRadius: 0,
        borderWidth: 0,
        fill: '-1',
      },
    ];
    if (overlayKey && c[overlayKey]) {
      datasets.push({
        label: 'β margin (smoothed — in sim)',
        data: c[overlayKey],
        borderColor: '#c084fc',
        borderDash: [6, 3],
        borderWidth: 2.5,
        pointRadius: 3,
        tension: 0.2,
        fill: false,
      });
    }
    if (refLine != null) {
      datasets.push({
        label: 'Legacy constant (0.175)',
        data: labels.map(function () { return refLine; }),
        borderColor: '#94a3b8',
        borderDash: [8, 4],
        borderWidth: 1.5,
        pointRadius: 0,
      });
    }

    new Chart(canvas.getContext('2d'), {
      type: 'line',
      data: { labels: labels, datasets: datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: {
            position: 'bottom',
            labels: { filter: function (item) { return item.text.indexOf('band') < 0; } },
          },
        },
        scales: {
          x: { title: { display: true, text: 'Week' } },
          y: { title: { display: true, text: label } },
        },
      },
    });
  }

  if (window.__WEEKLY_LOGISTIC_PAGE__) {
    makeBandChart(
      'wl-chart-margin',
      'beta_margin',
      'beta_margin',
      '#3d8bfd',
      'β margin (raw fit)',
      'beta_margin_smoothed'
    );
    makeBandChart('wl-chart-hfa-diff', 'beta_hfa_diff', 'beta_hfa_diff', '#22c55e', 'β HFA diff');
    makeBandChart('wl-chart-hfa-same', 'beta_hfa_same', null, '#f97316', 'β HFA same');
    return;
  }

  const canvas = document.getElementById('weekly-logistic-chart');
  if (!canvas) return;

  function series(label, data, color, dash) {
    return {
      label: label,
      data: data,
      borderColor: color,
      backgroundColor: color,
      borderWidth: 2,
      pointRadius: 3,
      tension: 0.15,
      borderDash: dash || [],
    };
  }

  new Chart(canvas.getContext('2d'), {
    type: 'line',
    data: {
      labels: labels,
      datasets: [
        series('β margin (Overall diff)', c.beta_margin, '#3d8bfd', []),
        series('β HFA different state', c.beta_hfa_diff, '#22c55e', []),
        series('β HFA same state', c.beta_hfa_same, '#f97316', [6, 4]),
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { position: 'bottom' } },
      scales: {
        x: { title: { display: true, text: 'Week' } },
        y: { title: { display: true, text: 'Logistic coefficient' } },
      },
    },
  });
})();