#!/usr/bin/env python3
"""
Network Chaos Engine - ZEROHUM-CHAOS v2
Injects network failures: latency, packet loss, partitions, DNS failures.
Uses tc netem and iptables for realistic network chaos.
"""

import subprocess
import logging
import time
import json
from datetime import datetime
from typing import Dict, List, Tuple, Optional

logger = logging.getLogger(__name__)


class NetworkChaos:
    """
    Network failure injection using tc netem and iptables.
    Simulates real-world network issues between services.
    """

    def __init__(self):
        self.active_chaos: List[Dict] = []
        logger.info("Network Chaos engine initialized")

    def _run_cmd(self, cmd: List[str], timeout: int = 10) -> Tuple[bool, str]:
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if result.returncode == 0:
                return True, result.stdout.strip()
            return False, result.stderr.strip() or result.stdout.strip()
        except subprocess.TimeoutExpired:
            return False, "Command timed out"
        except Exception as e:
            return False, str(e)

    def add_latency(self, container: str, latency_ms: int = 200,
                    jitter_ms: int = 50, duration: int = 30) -> Dict:
        """Add network latency to a container using tc netem."""
        logger.info(f"Adding {latency_ms}ms latency to {container}")

        cmds = [
            ['docker', 'exec', container, 'tc', 'qdisc', 'add',
             'dev', 'eth0', 'root', 'netem',
             'delay', f'{latency_ms}ms', f'{jitter_ms}ms']
        ]

        results = []
        for cmd in cmds:
            success, output = self._run_cmd(cmd)
            results.append({'cmd': ' '.join(cmd), 'success': success, 'output': output})

        chaos_entry = {
            'type': 'network_latency',
            'target': container,
            'latency_ms': latency_ms,
            'jitter_ms': jitter_ms,
            'duration': duration,
            'timestamp': datetime.utcnow().isoformat(),
            'status': 'active',
            'results': results
        }
        self.active_chaos.append(chaos_entry)
        return chaos_entry

    def add_packet_loss(self, container: str, loss_pct: float = 30.0,
                        duration: int = 30) -> Dict:
        """Add packet loss to a container."""
        logger.info(f"Adding {loss_pct}% packet loss to {container}")

        success, output = self._run_cmd([
            'docker', 'exec', container, 'tc', 'qdisc', 'add',
            'dev', 'eth0', 'root', 'netem',
            'loss', f'{loss_pct}%'
        ])

        chaos_entry = {
            'type': 'packet_loss',
            'target': container,
            'loss_pct': loss_pct,
            'duration': duration,
            'timestamp': datetime.utcnow().isoformat(),
            'status': 'active' if success else 'failed',
            'result': output
        }
        self.active_chaos.append(chaos_entry)
        return chaos_entry

    def network_partition(self, source: str, target_ip: str) -> Dict:
        """Create a network partition between two services using iptables."""
        logger.info(f"Creating network partition: {source} -> {target_ip}")

        success, output = self._run_cmd([
            'docker', 'exec', source, 'iptables',
            '-A', 'OUTPUT', '-d', target_ip, '-j', 'DROP'
        ])

        chaos_entry = {
            'type': 'network_partition',
            'source': source,
            'target_ip': target_ip,
            'timestamp': datetime.utcnow().isoformat(),
            'status': 'active' if success else 'failed',
            'result': output
        }
        self.active_chaos.append(chaos_entry)
        return chaos_entry

    def dns_failure(self, container: str, domain: str = 'prometheus') -> Dict:
        """Simulate DNS resolution failure by modifying /etc/hosts."""
        logger.info(f"Simulating DNS failure for {domain} in {container}")

        success, output = self._run_cmd([
            'docker', 'exec', container, 'sh', '-c',
            f'echo "127.0.0.1 {domain}" >> /etc/hosts'
        ])

        chaos_entry = {
            'type': 'dns_failure',
            'target': container,
            'domain': domain,
            'timestamp': datetime.utcnow().isoformat(),
            'status': 'active' if success else 'failed',
            'result': output
        }
        self.active_chaos.append(chaos_entry)
        return chaos_entry

    def bandwidth_throttle(self, container: str, rate_kbps: int = 100) -> Dict:
        """Throttle bandwidth to simulate slow network."""
        logger.info(f"Throttling bandwidth to {rate_kbps}kbps on {container}")

        cmds = [
            ['docker', 'exec', container, 'tc', 'qdisc', 'add',
             'dev', 'eth0', 'root', 'handle', '1:', 'tbf',
             'rate', f'{rate_kbps}kbit', 'burst', '32kbit', 'latency', '50ms']
        ]

        results = []
        for cmd in cmds:
            success, output = self._run_cmd(cmd)
            results.append({'cmd': ' '.join(cmd), 'success': success, 'output': output})

        chaos_entry = {
            'type': 'bandwidth_throttle',
            'target': container,
            'rate_kbps': rate_kbps,
            'timestamp': datetime.utcnow().isoformat(),
            'status': 'active',
            'results': results
        }
        self.active_chaos.append(chaos_entry)
        return chaos_entry

    def restore_network(self, container: str) -> Dict:
        """Remove all network chaos from a container."""
        logger.info(f"Restoring network for {container}")

        results = []
        for cmd in [
            ['docker', 'exec', container, 'tc', 'qdisc', 'del', 'dev', 'eth0', 'root'],
            ['docker', 'exec', container, 'iptables', '-F', 'OUTPUT'],
            ['docker', 'exec', container, 'sh', '-c', 'cp /etc/hosts.bak /etc/hosts 2>/dev/null; true']
        ]:
            success, output = self._run_cmd(cmd)
            results.append({'cmd': ' '.join(cmd), 'success': success})

        self.active_chaos = [c for c in self.active_chaos if c.get('target') != container]

        return {
            'type': 'network_restore',
            'target': container,
            'timestamp': datetime.utcnow().isoformat(),
            'status': 'restored',
            'results': results
        }

    def get_active_chaos(self) -> List[Dict]:
        return self.active_chaos.copy()

    def restore_all(self):
        for chaos in self.active_chaos:
            self.restore_network(chaos.get('target', ''))
        self.active_chaos.clear()
