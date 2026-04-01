#!/usr/bin/env python3
"""Standalone dependency mock service."""
from flask import Flask, jsonify, request
import logging
import time
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

state = {
    'healthy': True,
    'latency_ms': 0,
    'error_code': 503,
    'error_message': 'Service Unavailable',
    'request_count': 0,
    'failure_count': 0
}

@app.route('/health')
def health():
    state['request_count'] += 1
    if not state['healthy']:
        state['failure_count'] += 1
        return jsonify({'status': 'unhealthy', 'error': state['error_message']}), state['error_code']
    if state['latency_ms'] > 0:
        time.sleep(state['latency_ms'] / 1000.0)
    return jsonify({'status': 'healthy', 'service': 'dep-mock'}), 200

@app.route('/query')
def query():
    state['request_count'] += 1
    if not state['healthy']:
        state['failure_count'] += 1
        return jsonify({'error': state['error_message']}), state['error_code']
    if state['latency_ms'] > 0:
        time.sleep(state['latency_ms'] / 1000.0)
    return jsonify({'data': 'mock response', 'service': 'dep-mock', 'timestamp': datetime.utcnow().isoformat()}), 200

@app.route('/admin/state', methods=['GET', 'POST'])
def admin_state():
    if request.method == 'POST':
        data = request.get_json() or {}
        for key in ['healthy', 'latency_ms', 'error_code', 'error_message']:
            if key in data:
                state[key] = data[key]
        logger.info(f"State updated: {state}")
    return jsonify(state), 200

@app.route('/')
def index():
    return jsonify({'service': 'dep-mock', 'state': state}), 200

if __name__ == '__main__':
    logger.info("Starting dependency mock on port 5010")
    app.run(host='0.0.0.0', port=5010, debug=False, threaded=True)
