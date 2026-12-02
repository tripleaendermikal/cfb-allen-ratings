/* global Chart */
(function () {
  'use strict';

  const payload = window.__WEEKLY_LOGISTIC__;
  if (!payload || !payload.chart) return;

  const canvas = document.getElementById('weekly-logistic-chart');
  if (!canvas) return;

  const c = payload.chart;
  const weeks = c.weeks.map(function (w) { return 'W' + w; });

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
      labels: weeks,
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
      plugins: {
        legend: { position: 'bottom' },
        tooltip: {
          callbacks: {
            label: function (ctx) {
              return ctx.dataset.label + ': ' + (ctx.parsed.y != null ? ctx.parsed.y.toFixed(4) : '—');
            },
          },
        },
      },
      scales: {
        x: { title: { display: true, text: 'Week' } },
        y: { title: { display: true, text: 'Logistic coefficient' } },
      },
    },
  });
})();