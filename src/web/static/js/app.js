/* Wallpaper Scraper — Vanilla JS SPA */

let pollInterval = null;
let currentFilter = 'all';
let baserowConfigured = false;

// --- Init ---
document.addEventListener('DOMContentLoaded', () => {
    // Tab switching
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    // Initial load
    checkHealth();
    loadSettings();
    loadJobs();
    loadStats();

    // Start polling
    startPolling();
});

// --- Tabs ---
function switchTab(tabName) {
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

    const btn = document.querySelector(`.tab-btn[data-tab="${tabName}"]`);
    const content = document.getElementById(`tab-${tabName}`);
    if (btn) btn.classList.add('active');
    if (content) content.classList.add('active');

    // Refresh data on tab switch
    if (tabName === 'jobs') loadJobs();
    if (tabName === 'stats') loadStats();
    if (tabName === 'settings') loadSettings();
}

// --- Health Check ---
async function checkHealth() {
    try {
        const res = await fetch('/api/health');
        const data = await res.json();

        setDot('dot-browser', data.components.browser);
        setDot('dot-ai', data.components.ai_model);
        setDot('dot-baserow', data.baserow_configured);

        baserowConfigured = data.baserow_configured;
        updateBaserowWarning();
    } catch (e) {
        setDot('dot-browser', false);
        setDot('dot-ai', false);
        setDot('dot-baserow', false);
    }
}

function setDot(id, ok) {
    const dot = document.getElementById(id);
    if (dot) {
        dot.className = 'status-dot ' + (ok ? 'green' : 'red');
    }
}

function updateBaserowWarning() {
    const warning = document.getElementById('baserow-warning');
    const btn = document.getElementById('btn-scrape');
    const prompt = document.getElementById('baserow-setup-prompt');

    if (!baserowConfigured) {
        if (warning) warning.style.display = 'flex';
        if (btn) btn.disabled = true;
        if (prompt) prompt.style.display = 'block';
    } else {
        if (warning) warning.style.display = 'none';
        if (btn) btn.disabled = false;
        if (prompt) prompt.style.display = 'none';
    }
}

// --- Scraping ---
async function startScrape() {
    const urlsText = document.getElementById('scrape-urls').value.trim();
    if (!urlsText) {
        showToast('Please enter at least one URL', 'error');
        return;
    }

    const urls = urlsText.split('\n').map(u => u.trim()).filter(u => u);
    const maxPages = parseInt(document.getElementById('scrape-max-pages').value) || 50;
    const minWidth = parseInt(document.getElementById('scrape-min-width').value) || 1920;

    // Get selected aspect ratios
    const ratios = [];
    document.querySelectorAll('#tab-scrape .checkbox-group input:checked').forEach(cb => {
        ratios.push(cb.value);
    });

    const btn = document.getElementById('btn-scrape');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Starting...';

    try {
        const res = await fetch('/api/scrape', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                urls: urls,
                max_pages: maxPages,
                min_width: minWidth,
                min_height: 1080,
                aspect_ratios: ratios.length > 0 ? ratios : null,
            }),
        });

        const data = await res.json();

        if (res.ok) {
            showToast(`Job ${data.job_id} started!`, 'success');
            document.getElementById('scrape-urls').value = '';
            loadJobs();
        } else {
            showToast(data.detail || 'Failed to start scrape', 'error');
        }
    } catch (e) {
        showToast('Error: ' + e.message, 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = 'Start Scraping';
    }
}

// --- Jobs ---
async function loadJobs() {
    try {
        const res = await fetch('/api/jobs');
        const jobs = await res.json();

        renderJobs('recent-jobs', jobs.slice(0, 5));
        renderJobs('all-jobs', filterJobList(jobs, currentFilter));
    } catch (e) {
        // Silently fail on polling
    }
}

function filterJobList(jobs, filter) {
    if (filter === 'all') return jobs;
    return jobs.filter(j => j.status === filter);
}

function filterJobs(filter, btn) {
    currentFilter = filter;
    document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    loadJobs();
}

function renderJobs(containerId, jobs) {
    const container = document.getElementById(containerId);
    if (!container) return;

    if (!jobs || jobs.length === 0) {
        container.innerHTML = '<div class="loading-overlay">No jobs yet</div>';
        return;
    }

    container.innerHTML = jobs.map(job => {
        const progress = job.total > 0 ? Math.round((job.progress / job.total) * 100) : 0;
        const progressClass = job.status === 'completed' ? 'completed' : (job.status === 'failed' ? 'failed' : '');

        let errorsHtml = '';
        if (job.errors && job.errors.length > 0) {
            errorsHtml = `
                <div class="error-details">
                    <button class="error-toggle" onclick="this.nextElementSibling.classList.toggle('visible')">
                        Show errors (${job.errors.length})
                    </button>
                    <ul class="error-list">
                        ${job.errors.map(e => `<li>${escapeHtml(e)}</li>`).join('')}
                    </ul>
                </div>
            `;
        }

        const cancelBtn = (job.status === 'queued' || job.status === 'running')
            ? `<button class="btn btn-danger btn-sm" onclick="cancelJob('${job.id}')">Cancel</button>`
            : '';

        return `
            <div class="job-item">
                <div class="job-header">
                    <div>
                        <span class="job-id">${job.id}</span>
                        ${cancelBtn}
                    </div>
                    <span class="job-status ${job.status}">${job.status}</span>
                </div>
                <div class="job-urls">${job.urls.map(u => escapeHtml(u)).join('<br>')}</div>
                ${job.status === 'running' || job.total > 0 ? `
                    <div class="progress-bar">
                        <div class="progress-fill ${progressClass}" style="width: ${progress}%"></div>
                    </div>
                ` : ''}
                <div class="job-message">${escapeHtml(job.message)}</div>
                ${job.stats && Object.keys(job.stats).length > 0 ? `
                    <div class="job-message" style="margin-top: 0.3rem; color: var(--text-muted);">
                        ${Object.entries(job.stats).map(([k, v]) => `${k}: ${v}`).join(' | ')}
                    </div>
                ` : ''}
                ${errorsHtml}
            </div>
        `;
    }).join('');
}

async function cancelJob(jobId) {
    try {
        const res = await fetch(`/api/jobs/${jobId}`, { method: 'DELETE' });
        if (res.ok) {
            showToast(`Job ${jobId} cancelled`, 'info');
            loadJobs();
        } else {
            showToast('Could not cancel job', 'error');
        }
    } catch (e) {
        showToast('Error: ' + e.message, 'error');
    }
}

// --- Settings ---
async function loadSettings() {
    try {
        const res = await fetch('/api/settings');
        const data = await res.json();

        // Resolution
        if (data.resolution) {
            setVal('set-min-width', data.resolution.min_width);
            setVal('set-min-height', data.resolution.min_height);
            if (data.resolution.target_aspect_ratios) {
                document.querySelectorAll('#set-ratios input[type="checkbox"]').forEach(cb => {
                    cb.checked = data.resolution.target_aspect_ratios.includes(cb.value);
                });
            }
        }

        // Scraper
        if (data.scraper) {
            setVal('set-delay', data.scraper.request_delay_seconds);
            setVal('set-max-pages', data.scraper.max_pages_per_site);
            setVal('set-concurrent', data.scraper.max_concurrent_downloads);
            setVal('set-timeout', data.scraper.page_load_timeout_seconds);
        }

        // Compression
        if (data.compression) {
            const q = data.compression.quality || 85;
            setVal('set-quality', q);
            document.getElementById('quality-value').textContent = q;
        }

        // Dedup
        if (data.deduplication) {
            document.getElementById('set-dedup-enabled').checked = data.deduplication.enabled !== false;
            setVal('set-hamming', data.deduplication.hamming_distance_threshold);
            document.getElementById('set-dedup-baserow').checked = data.deduplication.check_baserow !== false;
        }

        // Baserow (if exists)
        if (data.baserow) {
            if (data.baserow.api_url) setVal('br-url', data.baserow.api_url);
            if (data.baserow.table_id) setVal('br-table', data.baserow.table_id);
            // Don't fill masked token
        }
    } catch (e) {
        // Silently fail
    }
}

async function saveSettings() {
    const ratios = [];
    document.querySelectorAll('#set-ratios input:checked').forEach(cb => ratios.push(cb.value));

    const payload = {
        resolution: {
            min_width: parseInt(document.getElementById('set-min-width').value),
            min_height: parseInt(document.getElementById('set-min-height').value),
            target_aspect_ratios: ratios,
        },
        scraper: {
            request_delay_seconds: parseFloat(document.getElementById('set-delay').value),
            max_pages_per_site: parseInt(document.getElementById('set-max-pages').value),
            max_concurrent_downloads: parseInt(document.getElementById('set-concurrent').value),
            page_load_timeout_seconds: parseInt(document.getElementById('set-timeout').value),
        },
        compression: {
            quality: parseInt(document.getElementById('set-quality').value),
        },
        deduplication: {
            enabled: document.getElementById('set-dedup-enabled').checked,
            hamming_distance_threshold: parseInt(document.getElementById('set-hamming').value),
            check_baserow: document.getElementById('set-dedup-baserow').checked,
        },
    };

    try {
        const res = await fetch('/api/settings', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });

        if (res.ok) {
            showToast('Settings saved!', 'success');
            const saved = document.getElementById('settings-saved');
            saved.style.display = 'inline';
            setTimeout(() => { saved.style.display = 'none'; }, 3000);
        } else {
            showToast('Failed to save settings', 'error');
        }
    } catch (e) {
        showToast('Error: ' + e.message, 'error');
    }
}

// --- Baserow ---
function toggleTokenVisibility() {
    const input = document.getElementById('br-token');
    const btn = input.nextElementSibling;
    if (input.type === 'password') {
        input.type = 'text';
        btn.textContent = 'Hide';
    } else {
        input.type = 'password';
        btn.textContent = 'Show';
    }
}

async function testBaserow() {
    const resultDiv = document.getElementById('baserow-result');
    resultDiv.innerHTML = '<span class="spinner"></span> Testing...';

    // Save first so the test uses current values
    await saveBaserowSilent();

    try {
        const res = await fetch('/api/baserow/test', { method: 'POST' });
        const data = await res.json();

        if (data.success) {
            resultDiv.innerHTML = `<div class="result-box success">Connected! ${data.row_count} rows in table.</div>`;
        } else {
            resultDiv.innerHTML = `<div class="result-box error">Failed: ${escapeHtml(data.message)}</div>`;
        }
    } catch (e) {
        resultDiv.innerHTML = `<div class="result-box error">Error: ${escapeHtml(e.message)}</div>`;
    }
}

async function saveBaserowSilent() {
    const url = document.getElementById('br-url').value.trim();
    const token = document.getElementById('br-token').value.trim();
    const tableId = parseInt(document.getElementById('br-table').value) || 810;

    if (!url || !token) return;

    await fetch('/api/baserow/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_url: url, api_token: token, table_id: tableId }),
    });
}

async function saveBaserow() {
    const url = document.getElementById('br-url').value.trim();
    const token = document.getElementById('br-token').value.trim();
    const tableId = parseInt(document.getElementById('br-table').value) || 810;

    if (!url || !token) {
        showToast('Please enter Baserow URL and API token', 'error');
        return;
    }

    try {
        const res = await fetch('/api/baserow/config', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ api_url: url, api_token: token, table_id: tableId }),
        });

        if (res.ok) {
            showToast('Baserow config saved!', 'success');
            baserowConfigured = true;
            updateBaserowWarning();
            checkHealth();
        } else {
            showToast('Failed to save Baserow config', 'error');
        }
    } catch (e) {
        showToast('Error: ' + e.message, 'error');
    }
}

// --- Stats ---
async function loadStats() {
    try {
        const res = await fetch('/api/stats');
        const data = await res.json();

        setText('stat-scraped', data.total_scraped || 0);
        setText('stat-uploaded', data.total_uploaded || 0);
        setText('stat-dupes', data.total_duplicates || 0);
        setText('stat-errors', data.total_errors || 0);
        setText('stat-ai-model', data.ai_model || 'BLIP-base');
        setText('stat-browser-status', data.browser_ready ? 'Ready' : 'Down');
        setText('stat-ai-status', data.ai_ready ? 'Ready' : 'Down');

        // Uptime
        const health = await fetch('/api/health').then(r => r.json());
        const secs = Math.floor(health.uptime_seconds || 0);
        const hours = Math.floor(secs / 3600);
        const mins = Math.floor((secs % 3600) / 60);
        setText('stat-uptime', `${hours}h ${mins}m`);
    } catch (e) {
        // Silently fail
    }
}

// --- Polling ---
function startPolling() {
    pollInterval = setInterval(async () => {
        await loadJobs();
        await checkHealth();
    }, 3000);
}

// --- Toast ---
function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);

    setTimeout(() => {
        toast.style.animation = 'fadeOut 0.3s ease forwards';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// --- Helpers ---
function setVal(id, value) {
    const el = document.getElementById(id);
    if (el && value !== undefined && value !== null) el.value = value;
}

function setText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
}

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}
