#!/usr/bin/env python3
"""
Disk I/O Chaos Engine - ZEROHUM-CHAOS v2
Injects disk failures: disk fill, I/O throttle, read/write errors.
"""

import subprocess
import logging
import time
from datetime import datetime
from typing import Dict, List, Tuple

logger = logging.getLogger(__name__)


class DiskChaos:
    """Disk failure injection for containers."""

    def __init__(self):
        self.active_chaos: List[Dict] = []
        logger.info("Disk Chaos engine initialized")

    def _run_cmd(self, cmd: List[str], timeout: int = 10) -> Tuple[bool, str]:
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if result.returncode == 0:
                return True, result.stdout.strip()
            return False, result.stderr.strip() or result.stdout.strip()
        except Exception as e:
            return False, str(e)

    def fill_disk(self, container: str, size_mb: int = 100) -> Dict:
        """Fill container disk to simulate disk full condition."""
        logger.info(f"Filling disk in {container} with {size_mb}MB")

        success, output = self._run_cmd([
            'docker', 'exec', container, 'sh', '-c',
            f'dd if=/dev/zero of=/tmp/chaos-fill bs=1M count={size_mb} 2>&1'
        ], timeout=30)

        chaos_entry = {
            'type': 'disk_fill',
            'target': container,
            'size_mb': size_mb,
            'timestamp': datetime.utcnow().isoformat(),
            'status': 'active' if success else 'failed',
            'result': output
        }
        self.active_chaos.append(chaos_entry)
        return chaos_entry

    def throttle_io(self, container: str, read_bps: str = '1m',
                    write_bps: str = '1m') -> Dict:
        """Throttle disk I/O using cgroups."""
        logger.info(f"Throttling I/O on {container}: read={read_bps}, write={write_bps}")

        container_id_result = self._run_cmd([
            'docker', 'inspect', '--format={{.Id}}', container
        ])

        if not container_id_result[0]:
            return {'type': 'io_throttle', 'target': container, 'status': 'failed',
                    'result': 'Could not get container ID'}

        container_id = container_id_result[1][:12]

        results = []
        for op, bps in [('read', read_bps), ('write', write_bps)]:
            success, output = self._run_cmd([
                'sh', '-c',
                f'echo "{container_id} {bps}" > /sys/fs/cgroup/blkio/docker/{container_id}/blkio.throttle.{op}_bps_device 2>&1 || true'
            ])
            results.append({'operation': op, 'success': success})

        chaos_entry = {
            'type': 'io_throttle',
            'target': container,
            'read_bps': read_bps,
            'write_bps': write_bps,
            'timestamp': datetime.utcnow().isoformat(),
            'status': 'active',
            'results': results
        }
        self.active_chaos.append(chaos_entry)
        return chaos_entry

    def cleanup_disk(self, container: str) -> Dict:
        """Remove disk chaos artifacts."""
        logger.info(f"Cleaning up disk chaos in {container}")

        success, output = self._run_cmd([
            'docker', 'exec', container, 'sh', '-c',
            'rm -f /tmp/chaos-fill /tmp/chaos-io-* 2>/dev/null; true'
        ])

        self.active_chaos = [c for c in self.active_chaos if c.get('target') != container]

        return {
            'type': 'disk_cleanup',
            'target': container,
            'timestamp': datetime.utcnow().isoformat(),
            'status': 'cleaned',
            'result': output
        }
