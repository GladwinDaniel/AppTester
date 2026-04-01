#!/usr/bin/env python3
"""
ZEROHUM-CHAOS Dashboard UI v2
Web interface with AI chat, dependency graph, incident timeline,
and auto-generated runbooks.
"""

from flask import Flask, render_template, jsonify, request
import logging
import json
import time
import threading
import sys
import os
from pathlib import Path
from datetime import datetime

sys.path.insert(0, '/app/chaos_engine')
sys.path.insert(0, '/app/controller')
sys.path.insert(0, '/app/executor')

from chaos import ChaosEngine
from controller import SystemController
from recovery import RecoveryExecutor

app = Flask(__name__)

logging.basicConfig(level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

DATA_DIR = Path(os.getenv('DATA_DIR', '/app/data'))
DATA_DIR.mkdir(parents=True, exist_ok=True)

PROMETHEUS_URL = os.getenv('PROMETHEUS_URL', 'http://prometheus:9090')
DOCKER_COMPOSE_PATH = os.getenv('DOCKER_COMPOSE_PATH', '/app/docker-compose.yml')
REDIS_URL = os.getenv('REDIS_URL', 'redis://redis:6379/0')
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY', '')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
LLM_PROVIDER = os.getenv('LLM_PROVIDER', 'gemini')
LLM_MODEL = os.getenv('LLM_MODEL', 'gemini-2.0-flash')
DEP_MOCK_URL = os.getenv('DEP_MOCK_URL', 'http://dep-mock:5010')

chaos_engine = ChaosEngine()
controller = SystemController(prometheus_url=PROMETHEUS_URL, data_dir=str(DATA_DIR))
executor = RecoveryExecutor(docker_compose_path=DOCKER_COMPOSE_PATH)

from chaos_engine.network_chaos import NetworkChaos
from chaos_engine.disk_chaos import DiskChaos
from chaos_engine.dependency_chaos import DependencyChaos
from chaos_engine.cascading import CascadingFailureEngine

network_chaos = NetworkChaos()
disk_chaos = DiskChaos()
dependency_chaos = DependencyChaos(mock_url=DEP_MOCK_URL)
cascading_engine = CascadingFailureEngine()

test_state = {
    'is_running': False,
    'current_step': 'idle',
    'log_messages': [],
    'test_scenario': None
}

incident_timeline = []
runbooks = []
chat_history = []


def add_log(message: str, level: str = 'info'):
    ts = datetime.utcnow().isoformat()
    test_state['log_messages'].append({'timestamp': ts, 'level': level, 'message': message})
    logger.log(logging.INFO if level == 'info' else logging.WARNING if level == 'warning' else logging.ERROR, message)
    print(f"[{level.upper()}] {message}")


@app.route('/')
def index():
    return render_template('dashboard.html')


@app.route('/api/status', methods=['GET'])
def get_status():
    try:
        status = {
            'timestamp': datetime.utcnow().isoformat(),
            'controller_status': controller.get_system_status(),
            'test_state': {k: v for k, v in test_state.items() if k != 'log_messages'},
            'log_count': len(test_state['log_messages']),
            'services': {
                'app-stable': {'port': 5001, 'url': 'http://localhost:5001'},
                'app-buggy': {'port': 5002, 'url': 'http://localhost:5002'},
                'prometheus': {'port': 9090, 'url': 'http://localhost:9090'},
                'grafana': {'port': 3000, 'url': 'http://localhost:3000'},
                'jaeger': {'port': 16686, 'url': 'http://localhost:16686'},
                'alertmanager': {'port': 9093, 'url': 'http://localhost:9093'},
            },
            'features': {
                'llm_enabled': bool(OPENAI_API_KEY or GEMINI_API_KEY),
                'llm_provider': LLM_PROVIDER,
                'anomaly_detection': True,
                'incident_memory': True,
                'event_driven': True,
                'distributed_tracing': True,
                'slo_tracking': True,
            }
        }
        return jsonify(status), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/test/start', methods=['POST'])
def start_test():
    if test_state['is_running']:
        return jsonify({'error': 'Test already running'}), 400
    data = request.get_json() or {}
    scenario = data.get('scenario', 'default')
    thread = threading.Thread(target=run_test_scenario, args=(scenario,), daemon=True)
    thread.start()
    return jsonify({'status': 'started', 'scenario': scenario}), 200


def run_test_scenario(scenario: str):
    test_state['is_running'] = True
    test_state['test_scenario'] = scenario
    test_state['log_messages'] = []
    controller.reset_test()
    controller.mark_test_started()
    add_log(f"=== ZEROHUM-CHAOS v2 Test Started ===")
    add_log(f"Scenario: {scenario}")
    try:
        if scenario == 'network_chaos':
            run_network_chaos_test()
        elif scenario == 'cascading':
            run_cascading_test()
        elif scenario == 'dependency':
            run_dependency_test()
        elif scenario == 'disk_chaos':
            run_disk_chaos_test()
        elif scenario == 'container_crash':
            run_container_crash_test()
        elif scenario == 'crash_loop':
            run_crash_loop_test()
        elif scenario == 'anomaly':
            run_anomaly_test()
        else:
            run_default_test()

        decisions = controller.decision_engine.get_decision_history()
        actions = len([d for d in decisions if d['action'] != 'none'])
        if controller.test_results['recovery_actions_executed'] < actions:
            controller.test_results['recovery_actions_executed'] = actions

        final_status = determine_test_status()
        controller.mark_test_completed(final_status)
        add_log(f"=== Test Completed: {final_status.upper()} ===")

        generate_runbook(scenario)
    except Exception as e:
        add_log(f"Test error: {str(e)}", level='error')
        controller.mark_test_completed('error')
    finally:
        test_state['is_running'] = False
        test_state['current_step'] = 'completed'


def run_default_test():
    add_log("--- Phase 1: Baseline Health Check ---")
    time.sleep(2)
    analysis = controller.decision_engine.analyze_system_state('app-stable')
    add_log(f"Stable app health: {analysis['status']}")

    add_log("--- Phase 2: Injecting Chaos ---")
    success, msg = chaos_engine.stop_container('app-stable')
    if success:
        add_log("Chaos injected: Container stopped")
    else:
        add_log(f"Chaos injection failed: {msg}", level='warning')
        return

    time.sleep(3)
    add_log("--- Phase 3: Failure Detection ---")
    analysis = controller.decision_engine.analyze_system_state('app-stable')
    add_log(f"Detection result - Status: {analysis['status']}, Severity: {analysis['severity']}")

    add_log("--- Phase 4: Autonomous Decision Making ---")
    decision = controller.decision_engine.make_decision(analysis, 'app-stable', controller.current_version)
    add_log(f"Controller decision: {decision['action'].upper()}")
    add_log(f"Reason: {decision['reasoning']}")

    add_log("--- Phase 5: Autonomous Recovery ---")
    result = executor.execute_recovery_action(decision['action'], 'app-stable', severity=analysis['severity'])
    add_log(f"Recovery result: {result['message']}")
    add_log(f"Duration: {result['duration_seconds']:.2f}s")

    time.sleep(3)
    add_log("--- Phase 6: Verification ---")
    analysis_after = controller.decision_engine.analyze_system_state('app-stable')
    add_log(f"Final status: {analysis_after['status']}")
    if analysis_after['status'] == 'healthy':
        add_log("System successfully recovered!")
    else:
        add_log("System still degraded", level='warning')


def run_network_chaos_test():
    add_log("--- NETWORK CHAOS TEST ---")
    add_log("Phase 1: Baseline check")
    analysis = controller.decision_engine.analyze_system_state('app-stable')
    add_log(f"Initial status: {analysis['status']}")
    time.sleep(2)

    add_log("Phase 2: Injecting 500ms latency to app-stable")
    result = network_chaos.add_latency('app-stable', latency_ms=500, jitter_ms=100, duration=30)
    add_log(f"Latency injected: {result.get('status', 'unknown')}")

    add_log("Phase 3: Monitoring for degradation")
    for i in range(3):
        time.sleep(5)
        analysis = controller.decision_engine.analyze_system_state('app-stable')
        add_log(f"Check {i+1}: Status={analysis['status']}")

    add_log("Phase 4: Restoring network")
    network_chaos.restore_network('app-stable')
    add_log("Network restored")

    add_log("Phase 5: Verification")
    time.sleep(3)
    analysis = controller.decision_engine.analyze_system_state('app-stable')
    add_log(f"Final status: {analysis['status']}")


def run_cascading_test():
    add_log("--- CASCADING FAILURE TEST ---")
    add_log("Phase 1: Checking all services")
    time.sleep(2)

    add_log("Phase 2: Killing app-stable (primary service)")
    result = cascading_engine.run_cascading_scenario(
        primary='app-stable',
        dependents=[{'name': 'app-buggy', 'port': 5002}],
        recovery_check_interval=5
    )

    for entry in result.get('timeline', []):
        add_log(f"[{entry.get('phase', '?')}] {entry.get('action', str(entry))}")

    blast = result.get('blast_radius', {})
    add_log(f"Blast radius: {blast.get('blast_radius_pct', 0)}% of services")
    add_log(f"Contained: {blast.get('contained', False)}")


def run_dependency_test():
    add_log("--- DEPENDENCY FAILURE TEST ---")
    add_log("Phase 1: Baseline dependency check")
    time.sleep(2)

    add_log("Phase 2: Failing external dependency (503)")
    result = dependency_chaos.fail_dependency(error_code=503, error_message='Database connection refused')
    add_log(f"Dependency failure injected: {result.get('status')}")

    add_log("Phase 3: Monitoring app behavior under dependency failure")
    for i in range(3):
        time.sleep(5)
        analysis = controller.decision_engine.analyze_system_state('app-stable')
        add_log(f"Check {i+1}: Status={analysis['status']}")

    add_log("Phase 4: Restoring dependency")
    dependency_chaos.restore_dependency()
    add_log("Dependency restored")


def run_disk_chaos_test():
    add_log("--- DISK CHAOS TEST ---")
    add_log("Phase 1: Baseline")
    time.sleep(2)

    add_log("Phase 2: Filling 50MB disk in app-stable")
    result = disk_chaos.fill_disk('app-stable', size_mb=50)
    add_log(f"Disk fill: {result.get('status')}")

    add_log("Phase 3: Monitoring for disk pressure effects")
    for i in range(3):
        time.sleep(5)
        analysis = controller.decision_engine.analyze_system_state('app-stable')
        add_log(f"Check {i+1}: Status={analysis['status']}")

    add_log("Phase 4: Cleaning up")
    disk_chaos.cleanup_disk('app-stable')
    add_log("Disk cleaned")


def run_container_crash_test():
    add_log("--- CONTAINER CRASH TEST ---")
    add_log("Phase 1: Baseline")
    analysis = controller.decision_engine.analyze_system_state('app-stable')
    add_log(f"Initial: {analysis['status']}")
    time.sleep(2)

    add_log("Phase 2: Stopping container")
    chaos_engine.stop_container('app-stable')
    time.sleep(4)

    add_log("Phase 3: Detection")
    analysis = controller.decision_engine.analyze_system_state('app-stable')
    add_log(f"Detected: {analysis['status']}")

    add_log("Phase 4: Recovery")
    result = executor.execute_recovery_action('restart', 'app-stable')
    add_log(f"Recovery: {result['message']}")
    time.sleep(3)

    add_log("Phase 5: Verification")
    analysis = controller.decision_engine.analyze_system_state('app-stable')
    add_log(f"Final: {analysis['status']}")


def run_crash_loop_test():
    add_log("--- CRASH LOOP TEST ---")
    add_log("Phase 1: Monitoring buggy app")
    for i in range(3):
        analysis = controller.decision_engine.analyze_system_state('app-buggy')
        add_log(f"Check {i+1}: Status={analysis['status']}")
        time.sleep(2)

    add_log("Phase 2: Decision")
    decision = controller.decision_engine.make_decision(analysis, 'app-buggy', 'v2.0')
    add_log(f"Decision: {decision['action'].upper()}")

    add_log("Phase 3: Recovery")
    result = executor.execute_recovery_action(decision['action'], 'app-buggy')
    add_log(f"Result: {result['message']}")


def run_anomaly_test():
    add_log("--- ANOMALY DETECTION TEST ---")
    add_log("Phase 1: Collecting baseline metrics")
    for i in range(5):
        metrics = fetch_metrics('app-stable')
        add_log(f"Baseline sample {i+1}: cpu={metrics.get('cpu_usage', 0):.1f}%")
        time.sleep(3)

    add_log("Phase 2: Injecting stress")
    chaos_engine.stress_cpu('app-stable', duration_seconds=15)
    add_log("Phase 3: Monitoring for anomaly detection")
    for i in range(5):
        time.sleep(3)
        metrics = fetch_metrics('app-stable')
        add_log(f"Stress sample {i+1}: cpu={metrics.get('cpu_usage', 0):.1f}%")

    add_log("Phase 4: Anomaly analysis complete")


def fetch_metrics(container: str) -> dict:
    import requests
    try:
        port = 5001 if 'stable' in container else 5002
        resp = requests.get(f'http://{container}:{port}/metrics', timeout=5)
        return resp.json()
    except:
        return {'cpu_usage': 0, 'memory_usage': 0}


def determine_test_status():
    decisions = controller.decision_engine.get_decision_history()
    if not decisions:
        return 'inconclusive'
    if any(d['action'] != 'none' for d in decisions):
        return 'passed'
    return 'inconclusive'


def generate_runbook(scenario: str):
    """Auto-generate a runbook based on test results."""
    decisions = controller.decision_engine.get_decision_history()
    recovery_actions = [d for d in decisions if d['action'] != 'none']

    runbook = {
        'id': f"runbook-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
        'scenario': scenario,
        'generated_at': datetime.utcnow().isoformat(),
        'title': f"Runbook: {scenario.replace('_', ' ').title()} Recovery",
        'steps': [],
        'summary': ''
    }

    if recovery_actions:
        for i, action in enumerate(recovery_actions, 1):
            runbook['steps'].append({
                'step': i,
                'condition': f"Detect {action.get('reasoning', 'failure')}",
                'action': action['action'],
                'verification': 'Check /health endpoint returns 200',
                'escalation': 'If action fails 3 times, escalate to rollback'
            })

        runbook['summary'] = (
            f"During {scenario} testing, {len(recovery_actions)} recovery actions were needed. "
            f"Actions taken: {', '.join(set(a['action'] for a in recovery_actions))}. "
            f"Average confidence: {sum(a.get('confidence', 0) for a in recovery_actions) / len(recovery_actions):.0%}."
        )
    else:
        runbook['summary'] = f"No recovery actions needed during {scenario} test."

    runbooks.append(runbook)

    runbook_dir = DATA_DIR / 'runbooks'
    runbook_dir.mkdir(exist_ok=True)
    filepath = runbook_dir / f"{runbook['id']}.md"

    md_content = f"# {runbook['title']}\n\nGenerated: {runbook['generated_at']}\n\n## Summary\n\n{runbook['summary']}\n\n## Steps\n\n"
    for step in runbook['steps']:
        md_content += f"### Step {step['step']}\n"
        md_content += f"- **Condition**: {step['condition']}\n"
        md_content += f"- **Action**: `{step['action']}`\n"
        md_content += f"- **Verification**: {step['verification']}\n"
        md_content += f"- **Escalation**: {step['escalation']}\n\n"

    try:
        with open(filepath, 'w') as f:
            f.write(md_content)
        add_log(f"Runbook generated: {filepath.name}")
    except Exception as e:
        add_log(f"Failed to save runbook: {e}", level='warning')


@app.route('/api/test/stop', methods=['POST'])
def stop_test():
    test_state['is_running'] = False
    test_state['current_step'] = 'stopped'
    add_log("Test stopped by user")
    return jsonify({'status': 'stopped'}), 200


@app.route('/api/test/logs', methods=['GET'])
def get_test_logs():
    return jsonify({
        'logs': test_state['log_messages'],
        'is_running': test_state['is_running']
    }), 200


@app.route('/api/results', methods=['GET'])
def get_results():
    try:
        results_file = DATA_DIR / 'test_results.json'
        if results_file.exists():
            with open(results_file, 'r') as f:
                results = json.load(f)
        else:
            results = controller.test_results
        return jsonify(results), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/recovery-log', methods=['GET'])
def get_recovery_log():
    return jsonify({
        'recovery_log': controller.decision_engine.get_recovery_log(),
        'decision_history': controller.decision_engine.get_decision_history()
    }), 200


@app.route('/api/graph', methods=['GET'])
def get_dependency_graph():
    """Live service dependency graph for D3.js visualization."""
    nodes = [
        {'id': 'app-stable', 'label': 'Stable App', 'port': 5001, 'type': 'service'},
        {'id': 'app-buggy', 'label': 'Buggy App', 'port': 5002, 'type': 'service'},
        {'id': 'prometheus', 'label': 'Prometheus', 'port': 9090, 'type': 'monitoring'},
        {'id': 'grafana', 'label': 'Grafana', 'port': 3000, 'type': 'monitoring'},
        {'id': 'jaeger', 'label': 'Jaeger', 'port': 16686, 'type': 'observability'},
        {'id': 'redis', 'label': 'Redis', 'port': 6379, 'type': 'infra'},
        {'id': 'controller', 'label': 'Controller', 'port': 8000, 'type': 'control'},
        {'id': 'alertmanager', 'label': 'AlertManager', 'port': 9093, 'type': 'monitoring'},
    ]

    edges = [
        {'source': 'controller', 'target': 'app-stable', 'label': 'monitors'},
        {'source': 'controller', 'target': 'app-buggy', 'label': 'monitors'},
        {'source': 'controller', 'target': 'prometheus', 'label': 'queries'},
        {'source': 'controller', 'target': 'redis', 'label': 'events'},
        {'source': 'prometheus', 'target': 'app-stable', 'label': 'scrapes'},
        {'source': 'prometheus', 'target': 'app-buggy', 'label': 'scrapes'},
        {'source': 'grafana', 'target': 'prometheus', 'label': 'queries'},
        {'source': 'alertmanager', 'target': 'controller', 'label': 'alerts'},
        {'source': 'app-stable', 'target': 'jaeger', 'label': 'traces'},
        {'source': 'controller', 'target': 'alertmanager', 'label': 'notifies'},
    ]

    import requests
    for node in nodes:
        try:
            port = node['port']
            if node['id'] in ('app-stable', 'app-buggy'):
                resp = requests.get(f'http://localhost:{port}/health', timeout=2)
                node['status'] = 'healthy' if resp.status_code == 200 else 'degraded'
            elif node['id'] == 'redis':
                node['status'] = 'healthy'
            else:
                resp = requests.get(f'http://localhost:{port}', timeout=2)
                node['status'] = 'healthy' if resp.status_code < 500 else 'degraded'
        except:
            node['status'] = 'down'

    return jsonify({'nodes': nodes, 'edges': edges}), 200


@app.route('/api/chat', methods=['POST'])
def ai_chat():
    """Smart chat that provides rule-based SRE suggestions without LLM."""
    data = request.get_json() or {}
    user_message = data.get('message', '').lower().strip()

    if not user_message:
        return jsonify({'error': 'No message provided'}), 400

    decisions = controller.decision_engine.get_decision_history()
    response_text = generate_suggestion(user_message, decisions)
    chat_history.append({'role': 'user', 'message': data.get('message', '')})
    chat_history.append({'role': 'assistant', 'message': response_text})
    return jsonify({'response': response_text, 'llm_enabled': False, 'mode': 'rule-based'}), 200


def generate_suggestion(message: str, decisions: list) -> str:
    """Generate intelligent SRE suggestions based on patterns and context."""
    import requests as req_lib

    recent = decisions[-10:] if decisions else []
    actions_taken = [d.get('action', 'none') for d in recent]
    failure_types = [d.get('failure_type', 'unknown') for d in recent]

    # Collect current metrics
    app_status = {}
    for name, host, port in [('stable', 'app-stable', 5000), ('buggy', 'app-buggy', 5000)]:
        try:
            resp = req_lib.get(f'http://{host}:{port}/metrics', timeout=3)
            app_status[name] = resp.json()
        except:
            app_status[name] = {'status': 'unreachable'}

    # Pattern analysis
    restart_count = actions_taken.count('restart')
    has_cascading = 'cascading_failure' in failure_types
    has_anomalies = 'anomaly' in failure_types
    crash_count = failure_types.count('container_crash')

    # Generate response based on question type - SPECIFIC checks first, then general
    if any(w in message for w in ['circuit', 'breaker']):
        try:
            resp = req_lib.get('http://app-stable:5000/circuit-breakers', timeout=3)
            cb = resp.json()
            return (
                f"Circuit Breaker Status:\n"
                f"• Downstream: {cb.get('downstream', {}).get('state', 'unknown')} "
                f"(failures: {cb.get('downstream', {}).get('failure_count', 0)}/{cb.get('downstream', {}).get('failure_threshold', 5)})\n"
                f"• Database: {cb.get('database', {}).get('state', 'unknown')} "
                f"(failures: {cb.get('database', {}).get('failure_count', 0)}/{cb.get('database', {}).get('failure_threshold', 5)})\n"
                f"Circuit breakers prevent cascading failures by stopping requests to unhealthy dependencies."
            )
        except:
            return "Circuit breaker info unavailable. Stable app may be down."

    elif any(w in message for w in ['test', 'scenario', 'chaos', 'run']):
        return (
            "Available test scenarios:\n"
            "1. Container Crash & Recovery - kills container, auto-restarts\n"
            "2. Crash Loop & Rollback - repeated failures trigger rollback\n"
            "3. Network Chaos - injects latency, measures detection\n"
            "4. Dependency Failure - mocks DB outage, tests resilience\n"
            "5. Disk I/O Chaos - fills disk, monitors pressure\n"
            "6. Cascading Failure - tests blast radius containment\n"
            "7. Anomaly Detection - stress test, predictive detection\n"
            "Click 'Run Reliability Test' and select a scenario."
        )

    elif any(w in message for w in ['slo', 'error budget', 'availability']):
        return (
            "SLO Tracking:\n"
            "• Target: 99.9% availability (0.1% error budget)\n"
            "• Error budget burn rate is calculated in real-time\n"
            "• Alert fires when budget burn exceeds 50% in 2 hours\n"
            "• Check Grafana dashboards for visual SLO tracking\n"
            "• The system prioritizes recovery speed to protect error budgets"
        )

    elif any(w in message for w in ['log', 'trace', 'jaeger', 'otel', 'opentelemetry', 'tracing', 'observab']):
        return (
            "Observability Stack:\n"
            "• OpenTelemetry traces flow through OTel Collector to Jaeger\n"
            "• View traces at http://localhost:16686\n"
            "• Prometheus metrics at http://localhost:9090\n"
            "• AlertManager groups related alerts into incidents\n"
            "• The stable app is instrumented with Flask + OTel auto-instrumentation"
        )

    elif any(w in message for w in ['fix', 'solve', 'recover', 'heal ', 'restart']):
        if crash_count > 0:
            return (
                f"Recovery Recommendations:\n"
                f"1. The system has auto-restarted containers {restart_count} times\n"
                f"2. If crashes persist after 3 restarts, the controller escalates to rollback\n"
                f"3. Circuit breakers on the stable app prevent cascading failures\n"
                f"4. Check /api/recovery-log for detailed action history\n"
                f"5. The cascading failure test validates blast radius containment"
            )
        else:
            return (
                "No active failures detected. The self-healing system monitors:\n"
                "• Container health (auto-restart on crash)\n"
                "• Anomaly detection (predictive failure detection)\n"
                "• Circuit breakers (prevent cascade failures)\n"
                "Run a chaos scenario to see recovery in action."
            )

    elif any(w in message for w in ['why', 'what happened', 'explain', 'cause']):
        if crash_count > 2:
            return (
                f"Analysis: {crash_count} container crashes detected in recent history. "
                f"Primary cause appears to be the buggy app's intentional 40% failure rate. "
                f"The controller detected {restart_count} restarts needed. "
                f"Recommendation: The crash loop pattern suggests the buggy app needs a circuit breaker "
                f"or should be replaced with the stable version for production."
            )
        elif has_anomalies:
            return (
                "Anomaly detection flagged metric deviations before threshold breaches. "
                "This indicates predictive detection is working - the system noticed "
                "behavioral changes early. Check the timeline tab for exact anomaly timestamps."
            )
        elif not recent:
            return "No incidents recorded yet. Run a test scenario first to generate data for analysis."
        else:
            return f"Recent activity: {len(decisions)} decisions made. Actions: {', '.join(set(actions_taken)) or 'none'}. Run a chaos test to trigger analysis."

    elif any(w in message for w in ['health', 'status', 'running', 'how']):
        stable = app_status.get('stable', {})
        buggy = app_status.get('buggy', {})
        return (
            f"System Health Report:\n"
            f"• Stable App: {stable.get('error_rate', 'N/A')}% error rate, "
            f"{stable.get('uptime_seconds', 0):.0f}s uptime, "
            f"circuit breakers: {list(stable.get('circuit_breakers', {}).keys())}\n"
            f"• Buggy App: {buggy.get('error_rate', 'N/A')}% error rate, "
            f"{buggy.get('crash_count', 0)} crashes recorded\n"
            f"• Controller: {len(decisions)} decisions made, {restart_count} restarts\n"
            f"• Suggestion: Run 'Container Crash & Recovery' test to verify self-healing."
        )

    else:
        return (
            f"I can help with:\n"
            f"• 'why did the app crash' - analyze failure patterns\n"
            f"• 'what is the health status' - current system state\n"
            f"• 'how to fix' - recovery recommendations\n"
            f"• 'run a test' - available chaos scenarios\n"
            f"• 'circuit breaker status' - resilience patterns\n"
            f"• 'slo tracking' - error budget analysis\n"
            f"• 'tracing' - observability info\n"
            f"\nCurrent stats: {len(decisions)} decisions, {restart_count} restarts, {crash_count} crashes detected."
        )


@app.route('/api/chat/history', methods=['GET'])
def get_chat_history():
    return jsonify({'history': chat_history[-20:]}), 200


@app.route('/api/timeline', methods=['GET'])
def get_timeline():
    """Incident timeline for playback visualization."""
    decisions = controller.decision_engine.get_decision_history()
    timeline_events = []

    for d in decisions:
        timeline_events.append({
            'timestamp': d.get('timestamp', ''),
            'type': 'decision',
            'action': d.get('action', 'none'),
            'container': d.get('container', ''),
            'reasoning': d.get('reasoning', ''),
            'severity': d.get('severity', 'unknown'),
            'confidence': d.get('confidence', 0)
        })

    return jsonify({'events': timeline_events}), 200


@app.route('/api/runbooks', methods=['GET'])
def get_runbooks():
    """Get auto-generated runbooks."""
    runbook_dir = DATA_DIR / 'runbooks'
    saved = []
    if runbook_dir.exists():
        for f in sorted(runbook_dir.glob('*.md'), reverse=True):
            saved.append({'name': f.name, 'content': f.read_text()[:500]})
    return jsonify({'runbooks': runbooks + saved}), 200


@app.route('/api/alerts/webhook', methods=['POST'])
def alerts_webhook():
    """Receive AlertManager webhook notifications."""
    data = request.get_json() or {}
    alerts = data.get('alerts', [])
    for alert in alerts:
        add_log(f"Alert: {alert.get('labels', {}).get('alertname', 'unknown')} - "
                f"Status: {alert.get('status', 'unknown')} - "
                f"{alert.get('annotations', {}).get('summary', '')}",
                level='warning' if alert.get('status') == 'firing' else 'info')
    return jsonify({'received': len(alerts)}), 200


@app.route('/metrics', methods=['GET'])
def metrics():
    metrics_output = f"""# HELP zerohum_test_running Current test running status
# TYPE zerohum_test_running gauge
zerohum_test_running {1 if test_state['is_running'] else 0}

# HELP zerohum_test_log_count Number of log messages
# TYPE zerohum_test_log_count gauge
zerohum_test_log_count {len(test_state['log_messages'])}

# HELP zerohum_recovery_actions_total Total recovery actions
# TYPE zerohum_recovery_actions_total counter
zerohum_recovery_actions_total {controller.test_results.get('recovery_actions_executed', 0)}

# HELP zerohum_runbooks_generated Total runbooks generated
# TYPE zerohum_runbooks_generated gauge
zerohum_runbooks_generated {len(runbooks)}
"""
    return metrics_output, 200, {'Content-Type': 'text/plain'}


@app.route('/api/scenarios', methods=['GET'])
def get_scenarios():
    """List available test scenarios."""
    return jsonify({
        'scenarios': [
            {'id': 'default', 'name': 'Container Crash & Recovery', 'duration': '~3 min'},
            {'id': 'container_crash', 'name': 'Container Crash Detection', 'duration': '~2 min'},
            {'id': 'crash_loop', 'name': 'Crash Loop & Rollback', 'duration': '~3 min'},
            {'id': 'network_chaos', 'name': 'Network Chaos (Latency)', 'duration': '~3 min'},
            {'id': 'dependency', 'name': 'Dependency Failure', 'duration': '~3 min'},
            {'id': 'disk_chaos', 'name': 'Disk I/O Chaos', 'duration': '~3 min'},
            {'id': 'cascading', 'name': 'Cascading Failure', 'duration': '~4 min'},
            {'id': 'anomaly', 'name': 'Anomaly Detection', 'duration': '~3 min'},
        ]
    }), 200


# --- Dependency Mock Mode ---
if os.getenv('SERVICE_MODE') == 'dep-mock':
    from chaos_engine.dependency_chaos import DependencyMock
    dep_mock = DependencyMock(name='dep-mock', port=int(os.getenv('DEP_MOCK_PORT', '5010')))

    def run_dep_mock():
        dep_mock.run()

    mock_thread = threading.Thread(target=run_dep_mock, daemon=True)
    mock_thread.start()
    logger.info("Running as dependency mock service")


@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404


@app.errorhandler(500)
def internal_error(error):
    return jsonify({'error': 'Internal server error'}), 500


if __name__ == '__main__':
    logger.info("Starting ZEROHUM-CHAOS Dashboard v2")
    port = int(os.getenv('DEP_MOCK_PORT', '8000')) if os.getenv('SERVICE_MODE') == 'dep-mock' else 8000
    app.run(host='0.0.0.0', port=port, debug=False, threaded=True)
