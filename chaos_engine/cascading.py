#!/usr/bin/env python3
"""
Cascading Failure Engine - ZEROHUM-CHAOS v2
Simulates cascading failures across service dependencies.
Tests circuit breakers, blast radius isolation, and dependency chains.
"""

import subprocess
import logging
import time
import threading
from datetime import datetime
from typing import Dict, List, Tuple, Optional

logger = logging.getLogger(__name__)


class CascadingFailureEngine:
    """
    Orchestrates multi-service failures to test cascading failure resilience.
    Takes down services in sequence and monitors blast radius.
    """

    def __init__(self):
        self.active_scenario: Optional[Dict] = None
        self.failure_timeline: List[Dict] = []
        self._monitoring = False
        logger.info("Cascading Failure Engine initialized")

    def _run_cmd(self, cmd: List[str], timeout: int = 10) -> Tuple[bool, str]:
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return result.returncode == 0, result.stdout.strip() or result.stderr.strip()
        except Exception as e:
            return False, str(e)

    def _check_service_health(self, container: str, port: int) -> bool:
        import requests
        try:
            resp = requests.get(f'http://localhost:{port}/health', timeout=3)
            return resp.status_code == 200
        except:
            return False

    def run_cascading_scenario(self, primary: str, dependents: List[Dict],
                               recovery_check_interval: int = 5) -> Dict:
        """
        Run a cascading failure scenario.

        Args:
            primary: Primary service to fail (e.g., 'app-stable')
            dependents: List of dependent services [{'name': 'app-buggy', 'port': 5002}]
            recovery_check_interval: Seconds between health checks

        Returns:
            Scenario results with timeline
        """
        logger.info(f"Starting cascading failure: primary={primary}")

        self.active_scenario = {
            'primary': primary,
            'dependents': dependents,
            'start_time': datetime.utcnow().isoformat(),
            'timeline': [],
            'blast_radius': {},
            'circuit_breakers_tripped': 0
        }

        timeline = self.active_scenario['timeline']

        # Phase 1: Check all services are healthy
        timeline.append({
            'phase': 'baseline',
            'timestamp': datetime.utcnow().isoformat(),
            'action': 'Checking all services healthy'
        })

        all_healthy_before = {}
        all_healthy_before[primary] = self._check_container_running(primary)
        for dep in dependents:
            all_healthy_before[dep['name']] = self._check_service_health(
                dep['name'], dep.get('port', 5000)
            )

        timeline.append({
            'phase': 'baseline',
            'timestamp': datetime.utcnow().isoformat(),
            'health': all_healthy_before
        })

        # Phase 2: Kill primary service
        timeline.append({
            'phase': 'chaos_injection',
            'timestamp': datetime.utcnow().isoformat(),
            'action': f'Stopping primary service: {primary}'
        })

        success, output = self._run_cmd(['docker', 'stop', primary])
        timeline.append({
            'phase': 'chaos_injection',
            'timestamp': datetime.utcnow().isoformat(),
            'result': 'stopped' if success else 'failed',
            'output': output
        })

        time.sleep(2)

        # Phase 3: Monitor dependent services for cascade
        timeline.append({
            'phase': 'cascade_monitoring',
            'timestamp': datetime.utcnow().isoformat(),
            'action': 'Monitoring dependent services for cascade effects'
        })

        cascade_effects = []
        for i in range(6):
            time.sleep(recovery_check_interval)
            snapshot = {
                'check': i + 1,
                'timestamp': datetime.utcnow().isoformat(),
                'services': {}
            }

            snapshot['services'][primary] = self._check_container_running(primary)
            for dep in dependents:
                healthy = self._check_service_health(dep['name'], dep.get('port', 5000))
                snapshot['services'][dep['name']] = healthy

                if not healthy and all_healthy_before.get(dep['name'], True):
                    cascade_effects.append({
                        'service': dep['name'],
                        'check_number': i + 1,
                        'timestamp': snapshot['timestamp']
                    })

            timeline.append(snapshot)

        # Phase 4: Calculate blast radius
        failed_services = [s for s, h in snapshot['services'].items() if not h]
        blast_radius = {
            'total_services': len(snapshot['services']),
            'failed_services': failed_services,
            'blast_radius_pct': round(len(failed_services) / len(snapshot['services']) * 100, 1),
            'cascade_effects': cascade_effects,
            'contained': len(cascade_effects) == 0
        }

        self.active_scenario['blast_radius'] = blast_radius

        # Phase 5: Recovery
        timeline.append({
            'phase': 'recovery',
            'timestamp': datetime.utcnow().isoformat(),
            'action': f'Restarting {primary}'
        })

        success, output = self._run_cmd(['docker', 'start', primary])
        timeline.append({
            'phase': 'recovery',
            'timestamp': datetime.utcnow().isoformat(),
            'result': 'restarted' if success else 'failed'
        })

        self.active_scenario['end_time'] = datetime.utcnow().isoformat()
        self.active_scenario['outcome'] = 'contained' if blast_radius['contained'] else 'cascaded'

        logger.info(f"Cascading scenario complete: blast_radius={blast_radius['blast_radius_pct']}%")

        return self.active_scenario

    def _check_container_running(self, container: str) -> bool:
        success, output = self._run_cmd(
            ['docker', 'inspect', '--format={{.State.Running}}', container]
        )
        return success and output.strip().lower() == 'true'

    def get_scenario_results(self) -> Optional[Dict]:
        return self.active_scenario

    def reset(self):
        self.active_scenario = None
        self.failure_timeline.clear()
