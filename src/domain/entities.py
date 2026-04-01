from enum import Enum
from datetime import datetime
from pydantic import BaseModel, Field
from typing import Optional
from uuid import UUID, uuid4


class HealthStatus(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


class ChaosScenario(str, Enum):
    CONTAINER_STOP = "container_stop"
    CONTAINER_KILL = "container_kill"
    NETWORK_LATENCY = "network_latency"
    NETWORK_PARTITION = "network_partition"
    CPU_STRESS = "cpu_stress"
    MEMORY_STRESS = "memory_stress"
    DISK_IO = "disk_io"
    PROCESS_RESTART = "process_restart"


class RecoveryAction(str, Enum):
    RESTART_CONTAINER = "restart_container"
    SCALE_UP = "scale_up"
    SCALE_DOWN = "scale_down"
    ROLLBACK = "rollback"
    ISOLATE = "isolate"
    NOTIFY = "notify"


class ExperimentStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    ABORTED = "aborted"


class ContainerInfo(BaseModel):
    id: str
    name: str
    image: str
    status: str
    health_status: HealthStatus = HealthStatus.UNKNOWN
    created_at: datetime = Field(default_factory=datetime.utcnow)
    restart_count: int = 0


class ChaosExperiment(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    name: str
    scenario: ChaosScenario
    target_container: str
    duration_seconds: int = 60
    status: ExperimentStatus = ExperimentStatus.PENDING
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class RecoveryResult(BaseModel):
    action: RecoveryAction
    success: bool
    message: str
    executed_at: datetime = Field(default_factory=datetime.utcnow)
    retry_count: int = 0


class SystemMetrics(BaseModel):
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    cpu_percent: float = 0.0
    memory_percent: float = 0.0
    memory_used_mb: float = 0.0
    memory_available_mb: float = 0.0
    disk_percent: float = 0.0
    network_bytes_sent: float = 0.0
    network_bytes_recv: float = 0.0


class HealthCheckResult(BaseModel):
    container_id: str
    container_name: str
    healthy: bool
    response_time_ms: float = 0.0
    status_code: Optional[int] = None
    error_message: Optional[str] = None
    checked_at: datetime = Field(default_factory=datetime.utcnow)


class CircuitBreakerState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker(BaseModel):
    name: str
    state: CircuitBreakerState = CircuitBreakerState.CLOSED
    failure_count: int = 0
    last_failure_time: Optional[datetime] = None
    threshold: int = 5
    timeout_seconds: int = 60
