#!/usr/bin/env python3
"""
Dependency Failure Chaos - ZEROHUM-CHAOS v2
Mocks external dependency failures: DB down, API 503s, DNS failures.
"""

import subprocess
import logging
import json
import time
from datetime import datetime
from typing import Dict, List, Tuple, Optional
from flask import Flask, jsonify
import threading

logger = logging.getLogger(__name__)


class DependencyMock:
    """
    Mock external dependency that can be controlled to return errors.
    Runs as a sidecar service that apps can depend on.
    """

    def __init__(self, name: str = 'dep-mock', port: int = 5010):
        self.name = name
        self.port = port
        self.app = Flask(name)
        self.state = {
            'healthy': True,
            'latency_ms': 0,
            'error_code': 503,
            'error_message': 'Service Unavailable',
            'request_count': 0,
            'failure_count': 0
        }
        self._setup_routes()

    def _setup_routes(self):
        @self.app.route('/health')
        def health():
            self.state['request_count'] += 1
            if not self.state['healthy']:
                self.state['failure_count'] += 1
                return jsonify({
                    'status': 'unhealthy',
                    'error': self.state['error_message']
                }), self.state['error_code']

            if self.state['latency_ms'] > 0:
                time.sleep(self.state['latency_ms'] / 1000.0)

            return jsonify({'status': 'healthy', 'service': self.name}), 200

        @self.app.route('/query')
        def query():
            self.state['request_count'] += 1
            if not self.state['healthy']:
                self.state['failure_count'] += 1
                return jsonify({
                    'error': self.state['error_message']
                }), self.state['error_code']

            if self.state['latency_ms'] > 0:
                time.sleep(self.state['latency_ms'] / 1000.0)

            return jsonify({
                'data': 'mock response',
                'service': self.name,
                'timestamp': datetime.utcnow().isoformat()
            }), 200

        @self.app.route('/admin/state', methods=['GET', 'POST'])
        def admin_state():
            if __import__('flask').request.method == 'POST':
                data = __import__('flask').request.get_json() or {}
                if 'healthy' in data:
                    self.state['healthy'] = data['healthy']
                if 'latency_ms' in data:
                    self.state['latency_ms'] = data['latency_ms']
                if 'error_code' in data:
                    self.state['error_code'] = data['error_code']
                if 'error_message' in data:
                    self.state['error_message'] = data['error_message']
                logger.info(f"Dependency mock state updated: {self.state}")
            return jsonify(self.state), 200

        @self.app.route('/')
        def index():
            return jsonify({
                'service': self.name,
                'state': self.state
            }), 200

    def run(self):
        logger.info(f"Starting dependency mock {self.name} on port {self.port}")
        self.app.run(host='0.0.0.0', port=self.port, debug=False, threaded=True)


class DependencyChaos:
    """
    Controls dependency mock services to simulate external failures.
    """

    def __init__(self, mock_url: str = 'http://dep-mock:5010'):
        self.mock_url = mock_url
        self.active_chaos: List[Dict] = []
        logger.info("Dependency Chaos engine initialized")

    def fail_dependency(self, error_code: int = 503,
                        error_message: str = 'Service Unavailable') -> Dict:
        """Make the dependency mock start returning errors."""
        import requests

        try:
            resp = requests.post(f'{self.mock_url}/admin/state', json={
                'healthy': False,
                'error_code': error_code,
                'error_message': error_message,
                'latency_ms': 0
            }, timeout=5)

            chaos_entry = {
                'type': 'dependency_failure',
                'target': self.mock_url,
                'error_code': error_code,
                'error_message': error_message,
                'timestamp': datetime.utcnow().isoformat(),
                'status': 'active'
            }
            self.active_chaos.append(chaos_entry)
            logger.info(f"Dependency failure injected: {error_code} {error_message}")
            return chaos_entry
        except Exception as e:
            logger.error(f"Failed to inject dependency failure: {e}")
            return {'type': 'dependency_failure', 'status': 'failed', 'error': str(e)}

    def slow_dependency(self, latency_ms: int = 5000) -> Dict:
        """Make the dependency mock respond slowly."""
        import requests

        try:
            resp = requests.post(f'{self.mock_url}/admin/state', json={
                'healthy': True,
                'latency_ms': latency_ms
            }, timeout=5)

            chaos_entry = {
                'type': 'dependency_latency',
                'target': self.mock_url,
                'latency_ms': latency_ms,
                'timestamp': datetime.utcnow().isoformat(),
                'status': 'active'
            }
            self.active_chaos.append(chaos_entry)
            return chaos_entry
        except Exception as e:
            return {'type': 'dependency_latency', 'status': 'failed', 'error': str(e)}

    def restore_dependency(self) -> Dict:
        """Restore dependency to healthy state."""
        import requests

        try:
            resp = requests.post(f'{self.mock_url}/admin/state', json={
                'healthy': True,
                'latency_ms': 0,
                'error_code': 200,
                'error_message': ''
            }, timeout=5)

            self.active_chaos.clear()
            return {
                'type': 'dependency_restore',
                'timestamp': datetime.utcnow().isoformat(),
                'status': 'restored'
            }
        except Exception as e:
            return {'type': 'dependency_restore', 'status': 'failed', 'error': str(e)}

    def get_state(self) -> Dict:
        import requests
        try:
            resp = requests.get(f'{self.mock_url}/admin/state', timeout=5)
            return resp.json()
        except Exception:
            return {'error': 'Cannot reach dependency mock'}
