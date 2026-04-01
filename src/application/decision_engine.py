from datetime import datetime, timedelta
from typing import List, Optional
from domain.entities import (
    HealthStatus, RecoveryAction, CircuitBreaker, CircuitBreakerState,
    HealthCheckResult, SystemMetrics
)


class DecisionEngine:
    def __init__(
        self,
        cpu_threshold: float = 80.0,
        memory_threshold: float = 85.0,
        response_time_threshold: float = 1000.0,
        consecutive_failures_threshold: int = 3
    ):
        self.cpu_threshold = cpu_threshold
        self.memory_threshold = memory_threshold
        self.response_time_threshold = response_time_threshold
        self.consecutive_failures_threshold = consecutive_failures_threshold
        
        self.circuit_breakers: dict[str, CircuitBreaker] = {}
        self.decision_history: List[dict] = []

    def assess_health_status(
        self, 
        metrics: SystemMetrics, 
        health_checks: List[HealthCheckResult]
    ) -> HealthStatus:
        failed_checks = sum(1 for h in health_checks if not h.healthy)
        total_checks = len(health_checks)
        
        if failed_checks == total_checks and total_checks > 0:
            return HealthStatus.CRITICAL
        
        if metrics.cpu_percent > self.cpu_threshold or metrics.memory_percent > self.memory_threshold:
            return HealthStatus.DEGRADED
        
        if failed_checks > 0 or any(h.response_time_ms > self.response_time_threshold for h in health_checks):
            return HealthStatus.DEGRADED
        
        if metrics.cpu_percent > self.cpu_threshold * 0.8 or metrics.memory_percent > self.memory_threshold * 0.8:
            return HealthStatus.DEGRADED
        
        return HealthStatus.HEALTHY

    def should_open_circuit_breaker(self, service_name: str, is_failure: bool) -> bool:
        if service_name not in self.circuit_breakers:
            self.circuit_breakers[service_name] = CircuitBreaker(name=service_name)
        
        cb = self.circuit_breakers[service_name]
        
        if is_failure:
            cb.failure_count += 1
            cb.last_failure_time = datetime.utcnow()
            
            if cb.failure_count >= cb.threshold:
                cb.state = CircuitBreakerState.OPEN
                return True
        else:
            cb.failure_count = 0
            cb.state = CircuitBreakerState.CLOSED
        
        return False

    def should_allow_request(self, service_name: str) -> bool:
        if service_name not in self.circuit_breakers:
            return True
        
        cb = self.circuit_breakers[service_name]
        
        if cb.state == CircuitBreakerState.CLOSED:
            return True
        
        if cb.state == CircuitBreakerState.OPEN:
            if cb.last_failure_time and \
               datetime.utcnow() - cb.last_failure_time > timedelta(seconds=cb.timeout_seconds):
                cb.state = CircuitBreakerState.HALF_OPEN
                return True
            return False
        
        if cb.state == CircuitBreakerState.HALF_OPEN:
            return True
        
        return True

    def decide_recovery_action(
        self,
        health_status: HealthStatus,
        metrics: SystemMetrics,
        consecutive_failures: int = 0
    ) -> List[RecoveryAction]:
        if health_status == HealthStatus.HEALTHY:
            return []
        
        actions = []
        
        if health_status == HealthStatus.CRITICAL:
            if consecutive_failures >= self.consecutive_failures_threshold:
                actions.append(RecoveryAction.ROLLBACK)
            actions.append(RecoveryAction.RESTART_CONTAINER)
            actions.append(RecoveryAction.NOTIFY)
        
        elif health_status == HealthStatus.DEGRADED:
            if metrics.cpu_percent > self.cpu_threshold:
                actions.append(RecoveryAction.SCALE_DOWN)
            elif metrics.memory_percent > self.memory_threshold:
                actions.append(RecoveryAction.RESTART_CONTAINER)
            
            if not actions:
                actions.append(RecoveryAction.SCALE_UP)
        
        return actions

    def analyze_and_decide(
        self,
        metrics: SystemMetrics,
        health_checks: List[HealthCheckResult]
    ) -> dict:
        health_status = self.assess_health_status(metrics, health_checks)
        
        consecutive_failures = sum(
            1 for h in health_checks 
            if not h.healthy
        )
        
        for cb_name in [h.container_name for h in health_checks]:
            self.should_open_circuit_breaker(cb_name, any(not h.healthy for h in health_checks))
        
        recommended_actions = self.decide_recovery_action(
            health_status, 
            metrics, 
            consecutive_failures
        )
        
        decision = {
            "timestamp": datetime.utcnow().isoformat(),
            "health_status": health_status.value,
            "metrics": {
                "cpu_percent": metrics.cpu_percent,
                "memory_percent": metrics.memory_percent
            },
            "health_checks_summary": {
                "total": len(health_checks),
                "passed": sum(1 for h in health_checks if h.healthy),
                "failed": sum(1 for h in health_checks if not h.healthy)
            },
            "recommended_actions": [a.value for a in recommended_actions],
            "circuit_breakers": {
                name: {
                    "state": cb.state.value,
                    "failure_count": cb.failure_count
                }
                for name, cb in self.circuit_breakers.items()
            }
        }
        
        self.decision_history.append(decision)
        return decision

    def get_decision_history(self, limit: int = 100) -> List[dict]:
        return self.decision_history[-limit:]
