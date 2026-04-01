/* ZEROHUM-CHAOS v2 Dashboard JavaScript */
const API_BASE = window.location.origin;
let testState = { isRunning: false, currentScenario: 'default', logCount: 0 };
let graphSimulation = null;

document.addEventListener('DOMContentLoaded', () => {
    updateSystemInfo();
    loadScenarios();
    setInterval(updateSystemInfo, 5000);
    setInterval(() => { if (testState.isRunning) updateTestLogs(); }, 1000);
    if (document.getElementById('autoRefreshGraph')?.checked) {
        setInterval(() => { if (document.getElementById('tab-graph').classList.contains('active')) refreshGraph(); }, 10000);
    }
});

// Tab switching
function switchTab(tabId) {
    document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    document.getElementById('tab-' + tabId).classList.add('active');
    event.target.classList.add('active');
    if (tabId === 'graph') refreshGraph();
    if (tabId === 'timeline') refreshTimeline();
    if (tabId === 'runbooks') refreshRunbooks();
    if (tabId === 'chat') loadChatHistory();
}

// Load scenarios from API
async function loadScenarios() {
    try {
        const resp = await fetch(API_BASE + '/api/scenarios');
        const data = await resp.json();
        if (data.scenarios) {
            const select = document.getElementById('scenarioSelect');
            select.innerHTML = '';
            data.scenarios.forEach(s => {
                const opt = document.createElement('option');
                opt.value = s.id;
                opt.textContent = `${s.name} (${s.duration})`;
                select.appendChild(opt);
            });
        }
    } catch (e) { console.log('Using default scenarios'); }
}

// Start test
async function startTest() {
    if (testState.isRunning) return;
    const scenario = document.getElementById('scenarioSelect').value;
    testState.isRunning = true;
    testState.currentScenario = scenario;
    testState.logCount = 0;
    document.getElementById('runBtn').disabled = true;
    document.getElementById('stopBtn').disabled = false;
    document.getElementById('logContainer').innerHTML = '';
    document.getElementById('resultsContainer').innerHTML = '<p class="results-placeholder">Test running...</p>';
    document.getElementById('progressFill').style.width = '0%';
    document.getElementById('progressText').textContent = 'Starting...';
    try {
        await fetch(API_BASE + '/api/test/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ scenario })
        });
    } catch (e) {
        document.getElementById('progressText').textContent = 'Error: ' + e.message;
        testState.isRunning = false;
        document.getElementById('runBtn').disabled = false;
        document.getElementById('stopBtn').disabled = true;
    }
}

async function stopTest() {
    await fetch(API_BASE + '/api/test/stop', { method: 'POST' });
    testState.isRunning = false;
    document.getElementById('runBtn').disabled = false;
    document.getElementById('stopBtn').disabled = true;
}

// Update logs
async function updateTestLogs() {
    try {
        const resp = await fetch(API_BASE + '/api/test/logs');
        const data = await resp.json();
        const container = document.getElementById('logContainer');
        if (data.logs && data.logs.length > testState.logCount) {
            const newLogs = data.logs.slice(testState.logCount);
            newLogs.forEach(log => {
                const el = document.createElement('div');
                el.className = 'log-entry';
                el.innerHTML = `<span class="log-timestamp">${log.timestamp.substring(11, 19)}</span> <span class="log-level ${log.level}">[${log.level.toUpperCase()}]</span> <span class="log-message">${log.message}</span>`;
                container.appendChild(el);
            });
            container.scrollTop = container.scrollHeight;
            testState.logCount = data.logs.length;
            const progress = Math.min((data.logs.length / 30) * 100, 100);
            document.getElementById('progressFill').style.width = progress + '%';
            document.getElementById('progressText').textContent = data.logs[data.logs.length - 1]?.message || '';
        }
        if (!data.is_running && testState.isRunning) {
            testState.isRunning = false;
            document.getElementById('runBtn').disabled = false;
            document.getElementById('stopBtn').disabled = true;
            document.getElementById('progressFill').style.width = '100%';
            document.getElementById('progressText').textContent = 'Test completed';
            loadResults();
        }
    } catch (e) { console.error('Log update error:', e); }
}

async function loadResults() {
    try {
        const resp = await fetch(API_BASE + '/api/results');
        const data = await resp.json();
        const container = document.getElementById('resultsContainer');
        container.innerHTML = '';
        const cards = [
            { label: 'Status', value: data.final_status || data.status || 'pending', cls: (data.final_status === 'passed') ? 'success' : '' },
            { label: 'Failures Detected', value: data.failures_detected || 0 },
            { label: 'Recovery Actions', value: data.recovery_actions_executed || 0 },
            { label: 'Chaos Type', value: (data.chaos_injected || 'N/A').replace('_', ' ') },
        ];
        cards.forEach(c => {
            const div = document.createElement('div');
            div.className = 'result-card ' + (c.cls || '');
            div.innerHTML = `<div class="result-card-label">${c.label}</div><div class="result-card-value">${c.value}</div>`;
            container.appendChild(div);
        });
    } catch (e) { console.error('Results error:', e); }
}

function clearLogs() { document.getElementById('logContainer').innerHTML = ''; }

// Dependency Graph (D3.js)
async function refreshGraph() {
    try {
        const resp = await fetch(API_BASE + '/api/graph');
        const data = await resp.json();
        renderGraph(data.nodes, data.edges);
    } catch (e) { console.error('Graph error:', e); }
}

function renderGraph(nodes, edges) {
    const container = document.getElementById('graphContainer');
    container.innerHTML = '';
    const width = container.clientWidth;
    const height = container.clientHeight || 500;
    const svg = d3.select('#graphContainer').append('svg').attr('width', width).attr('height', height);

    const defs = svg.append('defs');
    defs.append('marker').attr('id', 'arrow').attr('viewBox', '0 -5 10 10').attr('refX', 25).attr('refY', 0)
        .attr('markerWidth', 6).attr('markerHeight', 6).attr('orient', 'auto')
        .append('path').attr('d', 'M0,-5L10,0L0,5').attr('fill', '#a0aec0');

    const simulation = d3.forceSimulation(nodes)
        .force('link', d3.forceLink(edges).id(d => d.id).distance(120))
        .force('charge', d3.forceManyBody().strength(-400))
        .force('center', d3.forceCenter(width / 2, height / 2))
        .force('collision', d3.forceCollide().radius(40));

    const link = svg.append('g').selectAll('line').data(edges).join('line')
        .attr('stroke', '#a0aec0').attr('stroke-width', 1.5).attr('marker-end', 'url(#arrow)');

    const linkLabel = svg.append('g').selectAll('text').data(edges).join('text')
        .attr('class', 'link-label').attr('text-anchor', 'middle').text(d => d.label);

    const node = svg.append('g').selectAll('g').data(nodes).join('g')
        .call(d3.drag().on('start', dragstart).on('drag', dragged).on('end', dragend));

    node.append('circle').attr('r', 20)
        .attr('class', d => 'node-' + (d.status || 'healthy'))
        .attr('stroke-width', 3);

    node.append('text').attr('class', 'node-label').attr('dy', 35).attr('text-anchor', 'middle')
        .text(d => d.label);

    node.append('title').text(d => `${d.label}\nStatus: ${d.status || 'unknown'}\nPort: ${d.port}`);

    simulation.on('tick', () => {
        link.attr('x1', d => d.source.x).attr('y1', d => d.source.y)
            .attr('x2', d => d.target.x).attr('y2', d => d.target.y);
        linkLabel.attr('x', d => (d.source.x + d.target.x) / 2)
            .attr('y', d => (d.source.y + d.target.y) / 2);
        node.attr('transform', d => `translate(${d.x},${d.y})`);
    });

    function dragstart(event, d) { if (!event.active) simulation.alphaTarget(0.3).restart(); d.fx = d.x; d.fy = d.y; }
    function dragged(event, d) { d.fx = event.x; d.fy = event.y; }
    function dragend(event, d) { if (!event.active) simulation.alphaTarget(0); d.fx = null; d.fy = null; }
}

// AI Chat
async function sendChat() {
    const input = document.getElementById('chatInput');
    const message = input.value.trim();
    if (!message) return;
    input.value = '';
    appendChat('user', message);
    try {
        const resp = await fetch(API_BASE + '/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message })
        });
        const data = await resp.json();
        appendChat('assistant', data.response || data.error || 'No response');
    } catch (e) { appendChat('assistant', 'Error: ' + e.message); }
}

function appendChat(role, text) {
    const container = document.getElementById('chatContainer');
    const div = document.createElement('div');
    div.className = 'chat-message ' + role;
    div.innerHTML = `<div class="role">${role}</div><div>${text}</div>`;
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
}

async function loadChatHistory() {
    try {
        const resp = await fetch(API_BASE + '/api/chat/history');
        const data = await resp.json();
        const container = document.getElementById('chatContainer');
        container.innerHTML = '';
        (data.history || []).forEach(m => appendChat(m.role, m.message));
    } catch (e) {}
}

// Timeline
async function refreshTimeline() {
    try {
        const resp = await fetch(API_BASE + '/api/timeline');
        const data = await resp.json();
        const container = document.getElementById('timelineContainer');
        if (!data.events || data.events.length === 0) {
            container.innerHTML = '<p class="placeholder">No events yet. Run a test to populate timeline.</p>';
            return;
        }
        container.innerHTML = '';
        data.events.forEach(ev => {
            const div = document.createElement('div');
            div.className = 'timeline-event severity-' + (ev.severity || 'low');
            div.innerHTML = `
                <div class="timeline-time">${ev.timestamp?.substring(11, 19) || ''}</div>
                <div class="timeline-action">${ev.action?.toUpperCase() || 'EVENT'}</div>
                <div class="timeline-detail">${ev.reasoning || ''}</div>
                <div class="timeline-detail">Container: ${ev.container || 'N/A'} | Confidence: ${Math.round((ev.confidence || 0) * 100)}%</div>
            `;
            container.appendChild(div);
        });
    } catch (e) { console.error('Timeline error:', e); }
}

// Runbooks
async function refreshRunbooks() {
    try {
        const resp = await fetch(API_BASE + '/api/runbooks');
        const data = await resp.json();
        const container = document.getElementById('runbooksContainer');
        if (!data.runbooks || data.runbooks.length === 0) {
            container.innerHTML = '<p class="placeholder">No runbooks yet.</p>';
            return;
        }
        container.innerHTML = '';
        data.runbooks.forEach(rb => {
            const div = document.createElement('div');
            div.className = 'runbook-card';
            div.innerHTML = `<h3>${rb.title || rb.name || 'Runbook'}</h3><pre>${rb.content || rb.summary || JSON.stringify(rb, null, 2)}</pre>`;
            container.appendChild(div);
        });
    } catch (e) { console.error('Runbooks error:', e); }
}

// System info
async function updateSystemInfo() {
    try {
        const resp = await fetch(API_BASE + '/api/status');
        const data = await resp.json();
        const container = document.getElementById('sysInfoContainer');
        container.innerHTML = '';
        const items = [
            { label: 'Version', value: 'v2.0.0' },
            { label: 'Test Running', value: data.test_state?.is_running ? 'Yes' : 'No' },
            { label: 'LLM Enabled', value: data.features?.llm_enabled ? 'Yes (GPT-4)' : 'No (Rule-based fallback)' },
            { label: 'Anomaly Detection', value: data.features?.anomaly_detection ? 'Active' : 'Inactive' },
            { label: 'Event Bus', value: data.features?.event_driven ? 'Active' : 'Inactive' },
            { label: 'Distributed Tracing', value: data.features?.distributed_tracing ? 'Jaeger' : 'None' },
        ];
        items.forEach(item => {
            const div = document.createElement('div');
            div.className = 'sys-info-item';
            div.innerHTML = `<div class="sys-info-label">${item.label}</div><div class="sys-info-value">${item.value}</div>`;
            container.appendChild(div);
        });
        // Status indicator
        const dot = document.querySelector('.status-dot');
        const text = document.querySelector('.status-text');
        if (data.test_state?.is_running) {
            dot.style.background = '#ecc94b';
            text.textContent = 'Test Running';
        } else {
            dot.style.background = '#48bb78';
            text.textContent = 'System Ready';
        }
    } catch (e) { console.error('Status error:', e); }
}
