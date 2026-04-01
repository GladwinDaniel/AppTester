#!/usr/bin/env python3
"""
Buggy Application Service - ZEROHUM-CHAOS v2
Intentionally unstable app with circuit breaker pattern.
Simulates failures with observability for testing autonomous recovery.
"""

from flask import Flask, jsonify, request
import logging
import sys
import os
import random
import time
import threading
from collections import deque
from datetime import datetime

app = Flask(__name__)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)

state_lock = threading.Lock()

app_state = {
    'version': 'buggy-v2.0',
    'status': 'unstable',
    'startup_time': datetime.utcnow().isoformat(),
    'requests_processed': 0,
    'failed_requests': 0,
    'crash_counter': 0,
    'request_history': deque(maxlen=100),
    'circuit_breaker_state': 'closed',
    'circuit_breaker_failures': 0,
}

MAX_ITERATIONS = 10000
MAX_CACHE_SIZE = 10


@app.route('/health', methods=['GET'])
def health_check():
    with state_lock:
        app_state['requests_processed'] += 1
        app_state['request_history'].append({
            'timestamp': datetime.utcnow().isoformat(),
            'pid': os.getpid(),
        })

    if random.random() < 0.4:
        with state_lock:
            app_state['failed_requests'] += 1
            app_state['crash_counter'] += 1
            app_state['circuit_breaker_failures'] += 1

            if app_state['circuit_breaker_failures'] >= 5:
                app_state['circuit_breaker_state'] = 'open'

        failure_type = random.choice(['exception', 'timeout', 'bad_response', 'division_error'])
        logger.error(f"Simulated crash! Type: {failure_type}")

        if failure_type == 'exception':
            raise Exception("Simulated application crash!")
        elif failure_type == 'timeout':
            time.sleep(12)
            return jsonify({'error': 'Request timeout'}), 504
        elif failure_type == 'division_error':
            return jsonify({'ratio': 0}), 200
        else:
            return jsonify({'status': 'unhealthy', 'error': 'Service degraded'}), 500

    if random.random() < 0.2:
        logger.warning("Slow response detected")
        time.sleep(3)

    with state_lock:
        failed_count = app_state['failed_requests']
        status = 'unhealthy' if failed_count > 2 else 'degraded'
        cb_state = app_state['circuit_breaker_state']

        if status == 'degraded' or status == 'healthy':
            app_state['circuit_breaker_failures'] = max(0, app_state['circuit_breaker_failures'] - 1)
            if app_state['circuit_breaker_failures'] == 0 and cb_state != 'open':
                app_state['circuit_breaker_state'] = 'closed'

    return jsonify({
        'status': status,
        'version': app_state['version'],
        'timestamp': datetime.utcnow().isoformat(),
        'crashes': app_state['crash_counter'],
        'circuit_breaker': cb_state
    }), 200 if failed_count == 0 else 503


@app.route('/metrics', methods=['GET'])
def metrics():
    with state_lock:
        if app_state['requests_processed'] == 0:
            error_rate = 0.0
        else:
            error_rate = (app_state['failed_requests'] / app_state['requests_processed']) * 100

        return jsonify({
            'version': app_state['version'],
            'total_requests': app_state['requests_processed'],
            'failed_requests': app_state['failed_requests'],
            'error_rate': round(error_rate, 2),
            'crash_count': app_state['crash_counter'],
            'circuit_breaker': app_state['circuit_breaker_state'],
            'status': 'unstable'
        }), 200


@app.route('/compute', methods=['POST'])
def compute():
    try:
        data = request.get_json() or {}
        try:
            iterations = int(data.get('iterations', 1000))
        except (ValueError, TypeError):
            return jsonify({'error': 'Invalid iterations parameter'}), 400

        if iterations < 1 or iterations > MAX_ITERATIONS:
            return jsonify({'error': f'Iterations must be 1-{MAX_ITERATIONS}'}), 400

        result = sum(i ** 2 for i in range(iterations))
        return jsonify({'result': result, 'iterations': iterations}), 200

    except Exception as e:
        logger.error(f"Compute failed: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/circuit-breaker', methods=['GET'])
def circuit_breaker_status():
    with state_lock:
        return jsonify({
            'state': app_state['circuit_breaker_state'],
            'failure_count': app_state['circuit_breaker_failures'],
            'threshold': 5
        }), 200


@app.route('/circuit-breaker/reset', methods=['POST'])
def reset_circuit_breaker():
    with state_lock:
        app_state['circuit_breaker_state'] = 'closed'
        app_state['circuit_breaker_failures'] = 0
    return jsonify({'state': 'closed', 'message': 'Circuit breaker reset'}), 200


@app.route('/info', methods=['GET'])
def info():
    with state_lock:
        return jsonify({
            'name': 'ZEROHUM-CHAOS Buggy Application',
            'version': app_state['version'],
            'description': 'Unstable service for testing autonomous recovery',
            'status': app_state['status'],
            'environment': os.getenv('ENVIRONMENT', 'testing')
        }), 200


@app.route('/', methods=['GET'])
def index():
    with state_lock:
        app_state['requests_processed'] += 1
        if random.random() < 0.15:
            app_state['failed_requests'] += 1
            return jsonify({'error': 'Service unavailable'}), 503

    return jsonify({
        'message': 'ZEROHUM-CHAOS Buggy Application v2 (Unstable)',
        'status': 'unstable',
        'version': app_state['version']
    }), 200


@app.route('/ready', methods=['GET'])
def readiness():
    with state_lock:
        is_ready = app_state['failed_requests'] < 3
    return jsonify({'ready': is_ready}), 200 if is_ready else 503


@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404


@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Internal server error: {error}")
    with state_lock:
        app_state['failed_requests'] += 1
    return jsonify({'error': 'Internal server error'}), 500


if __name__ == '__main__':
    logger.warning(f"Starting Buggy Application v{app_state['version']} (UNSTABLE)")
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
