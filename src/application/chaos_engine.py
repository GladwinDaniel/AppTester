import asyncio
import random
from datetime import datetime
from typing import Dict, Any, Optional
from uuid import UUID
from domain.entities import (
    ChaosScenario, ChaosExperiment, ExperimentStatus, 
    RecoveryAction, RecoveryResult
)


class ChaosEngine:
    def __init__(self):
        self.active_experiments: Dict[UUID, ChaosExperiment] = {}
        self._running = False

    async def inject_container_stop(self, container_name: str, duration: int) -> Dict[str, Any]:
        return {
            "action": "stop_container",
            "target": container_name,
            "duration": duration,
            "timestamp": datetime.utcnow().isoformat(),
            "status": "simulated"
        }

    async def inject_container_kill(self, container_name: str) -> Dict[str, Any]:
        return {
            "action": "kill_container",
            "target": container_name,
            "timestamp": datetime.utcnow().isoformat(),
            "status": "simulated"
        }

    async def inject_network_latency(self, target: str, delay_ms: int, duration: int) -> Dict[str, Any]:
        return {
            "action": "network_latency",
            "target": target,
            "delay_ms": delay_ms,
            "duration": duration,
            "timestamp": datetime.utcnow().isoformat(),
            "status": "simulated"
        }

    async def inject_cpu_stress(self, container_name: str, duration: int, load_percent: int) -> Dict[str, Any]:
        return {
            "action": "cpu_stress",
            "target": container_name,
            "load_percent": load_percent,
            "duration": duration,
            "timestamp": datetime.utcnow().isoformat(),
            "status": "simulated"
        }

    async def inject_memory_stress(self, container_name: str, duration: int, size_mb: int) -> Dict[str, Any]:
        return {
            "action": "memory_stress",
            "target": container_name,
            "size_mb": size_mb,
            "duration": duration,
            "timestamp": datetime.utcnow().isoformat(),
            "status": "simulated"
        }

    async def run_experiment(self, experiment: ChaosExperiment) -> ChaosExperiment:
        experiment.status = ExperimentStatus.RUNNING
        experiment.started_at = datetime.utcnow()
        self.active_experiments[experiment.id] = experiment

        try:
            if experiment.scenario == ChaosScenario.CONTAINER_STOP:
                await self.inject_container_stop(
                    experiment.target_container, 
                    experiment.duration_seconds
                )
            elif experiment.scenario == ChaosScenario.CONTAINER_KILL:
                await self.inject_container_kill(experiment.target_container)
            elif experiment.scenario == ChaosScenario.CPU_STRESS:
                await self.inject_cpu_stress(
                    experiment.target_container,
                    experiment.duration_seconds,
                    random.randint(50, 90)
                )
            elif experiment.scenario == ChaosScenario.MEMORY_STRESS:
                await self.inject_memory_stress(
                    experiment.target_container,
                    experiment.duration_seconds,
                    random.randint(100, 500)
                )
            elif experiment.scenario == ChaosScenario.NETWORK_LATENCY:
                await self.inject_network_latency(
                    experiment.target_container,
                    random.randint(100, 1000),
                    experiment.duration_seconds
                )
            
            experiment.status = ExperimentStatus.COMPLETED
        except Exception as e:
            experiment.status = ExperimentStatus.FAILED
        
        experiment.completed_at = datetime.utcnow()
        return experiment

    async def abort_experiment(self, experiment_id: UUID) -> bool:
        if experiment_id in self.active_experiments:
            self.active_experiments[experiment_id].status = ExperimentStatus.ABORTED
            return True
        return False

    def get_active_experiments(self) -> list:
        return list(self.active_experiments.values())


class RecoveryExecutor:
    def __init__(self, max_retries: int = 3, backoff_base: int = 2):
        self.max_retries = max_retries
        self.backoff_base = backoff_base

    async def restart_container(self, container_name: str) -> RecoveryResult:
        for attempt in range(self.max_retries):
            try:
                await asyncio.sleep(self.backoff_base ** attempt)
                return RecoveryResult(
                    action=RecoveryAction.RESTART_CONTAINER,
                    success=True,
                    message=f"Container {container_name} restarted successfully",
                    retry_count=attempt
                )
            except Exception as e:
                if attempt == self.max_retries - 1:
                    return RecoveryResult(
                        action=RecoveryAction.RESTART_CONTAINER,
                        success=False,
                        message=f"Failed to restart container: {str(e)}",
                        retry_count=attempt
                    )
        return RecoveryResult(
            action=RecoveryAction.RESTART_CONTAINER,
            success=False,
            message="Max retries exceeded"
        )

    async def scale_service(self, service_name: str, replicas: int) -> RecoveryResult:
        try:
            return RecoveryResult(
                action=RecoveryAction.SCALE_UP if replicas > 1 else RecoveryAction.SCALE_DOWN,
                success=True,
                message=f"Service {service_name} scaled to {replicas} replicas"
            )
        except Exception as e:
            return RecoveryResult(
                action=RecoveryAction.SCALE_UP,
                success=False,
                message=f"Failed to scale service: {str(e)}"
            )

    async def rollback_version(self, service_name: str, previous_version: str) -> RecoveryResult:
        try:
            return RecoveryResult(
                action=RecoveryAction.ROLLBACK,
                success=True,
                message=f"Service {service_name} rolled back to {previous_version}"
            )
        except Exception as e:
            return RecoveryResult(
                action=RecoveryAction.ROLLBACK,
                success=False,
                message=f"Failed to rollback: {str(e)}"
            )

    async def isolate_service(self, service_name: str) -> RecoveryResult:
        try:
            return RecoveryResult(
                action=RecoveryAction.ISOLATE,
                success=True,
                message=f"Service {service_name} isolated from network"
            )
        except Exception as e:
            return RecoveryResult(
                action=RecoveryAction.ISOLATE,
                success=False,
                message=f"Failed to isolate service: {str(e)}"
            )

    async def execute_recovery(self, action: RecoveryAction, target: str, **kwargs) -> RecoveryResult:
        if action == RecoveryAction.RESTART_CONTAINER:
            return await self.restart_container(target)
        elif action in [RecoveryAction.SCALE_UP, RecoveryAction.SCALE_DOWN]:
            return await self.scale_service(target, kwargs.get("replicas", 1))
        elif action == RecoveryAction.ROLLBACK:
            return await self.rollback_version(target, kwargs.get("version", "previous"))
        elif action == RecoveryAction.ISOLATE:
            return await self.isolate_service(target)
        else:
            return RecoveryResult(
                action=action,
                success=False,
                message=f"Unknown recovery action: {action}"
            )
