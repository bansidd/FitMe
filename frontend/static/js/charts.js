/**
 * FitMe Charts — Dashboard chart rendering with Chart.js
 */

// Chart instances (so we can destroy and recreate)
const charts = {};

// Chart.js default config for dark theme
Chart.defaults.color = '#9aa0a6';
Chart.defaults.borderColor = '#2d3148';
Chart.defaults.font.family = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif";

const chartColors = {
    steps: { border: '#4f8cff', bg: 'rgba(79, 140, 255, 0.15)' },
    calories: { border: '#f87171', bg: 'rgba(248, 113, 113, 0.15)' },
    heart_rate: { border: '#34d399', bg: 'rgba(52, 211, 153, 0.15)' },
    sleep: { border: '#a78bfa', bg: 'rgba(167, 139, 250, 0.15)' },
    weight: { border: '#fbbf24', bg: 'rgba(251, 191, 36, 0.15)' },
};

/**
 * Load all dashboard charts for the given period.
 */
async function loadAllCharts(days) {
    await Promise.all([
        loadChart('steps', days),
        loadChart('calories', days),
        loadChart('heart-rate', days),
        loadChart('sleep', days),
        loadChart('weight', Math.max(days, 30)),
    ]);
}

/**
 * Load and render a single metric chart.
 */
async function loadChart(metric, days) {
    try {
        const resp = await fetch(`/api/dashboard/${metric}?days=${days}`);
        const data = await resp.json();
        renderChart(metric, data);
    } catch (e) {
        console.error(`Failed to load ${metric} chart:`, e);
    }
}

/**
 * Render a chart from API response data.
 */
function renderChart(metric, apiData) {
    const canvasId = `${metric}-chart`;
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;

    // Destroy existing chart
    if (charts[metric]) {
        charts[metric].destroy();
    }

    const metricKey = metric.replace('-', '_');
    const colors = chartColors[metricKey] || chartColors.steps;

    const labels = apiData.data.map(d => formatChartDate(d.date));
    const values = apiData.data.map(d => d.value);

    // If no data, show placeholder
    if (values.length === 0) {
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#6b7280';
        ctx.font = '14px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('No data available', canvas.width / 2, canvas.height / 2);
        return;
    }

    const chartType = metric === 'weight' ? 'line' : 'bar';

    const config = {
        type: chartType,
        data: {
            labels: labels,
            datasets: [{
                label: metricKey.replace('_', ' '),
                data: values,
                borderColor: colors.border,
                backgroundColor: chartType === 'line' ? colors.bg : colors.border + '99',
                borderWidth: 2,
                fill: chartType === 'line',
                tension: 0.3,
                pointRadius: chartType === 'line' ? 3 : 0,
                pointHoverRadius: 5,
                borderRadius: chartType === 'bar' ? 4 : 0,
            }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            aspectRatio: 2,
            plugins: {
                legend: {
                    display: false,
                },
                tooltip: {
                    backgroundColor: '#22263a',
                    titleColor: '#e8eaed',
                    bodyColor: '#9aa0a6',
                    borderColor: '#2d3148',
                    borderWidth: 1,
                    cornerRadius: 8,
                    padding: 10,
                    callbacks: {
                        label: function(ctx) {
                            const val = ctx.parsed.y;
                            const units = {
                                steps: 'steps',
                                calories: 'kcal',
                                heart_rate: 'bpm',
                                sleep: 'hours',
                                weight: 'kg',
                            };
                            return `${val.toLocaleString()} ${units[metricKey] || ''}`;
                        },
                    },
                },
            },
            scales: {
                x: {
                    grid: {
                        display: false,
                    },
                    ticks: {
                        maxTicksLimit: 10,
                        font: { size: 11 },
                    },
                },
                y: {
                    beginAtZero: metric !== 'weight',
                    grid: {
                        color: 'rgba(45, 49, 72, 0.5)',
                    },
                    ticks: {
                        font: { size: 11 },
                        callback: function(val) {
                            if (val >= 1000) return (val / 1000).toFixed(1) + 'k';
                            return val;
                        },
                    },
                },
            },
            interaction: {
                intersect: false,
                mode: 'index',
            },
        },
    };

    charts[metric] = new Chart(canvas.getContext('2d'), config);
}

/**
 * Format ISO date string for chart labels.
 */
function formatChartDate(isoDate) {
    const d = new Date(isoDate + 'T00:00:00');
    return d.toLocaleDateString([], { month: 'short', day: 'numeric' });
}
