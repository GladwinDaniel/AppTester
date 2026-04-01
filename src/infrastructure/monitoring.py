import asyncio
import httpx
from typing import Optional, Dict, Any, List
from datetime import datetime
from domain.entities import HealthCheckResult, SystemMetrics, ContainerInfo, HealthStatus


class MetricsCollector:
    def __init__(self, prometheus_url: str = "http://prometheus:9090"):
        self.prometheus_url = prometheus_url
        self._cache: Dict[str, Any] = {}
        self._cache_ttl = 5

    async def query_prometheus(self, query: str) -> Optional[Dict]:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    f"{self.prometheus_url}/api/v1/query",
                    params={"query": query}
                )
                if response.status_code == 200:
                    data = response.json()
                    if data.get("status") == "success":
                        return data.get("data", {})
        except Exception:
            pass
        return None

    async def get_container_metrics(self, container_name: str) -> Optional[Dict[str, Any]]:
        queries = {
            "cpu": f'container_cpu_usage_seconds_total{{name="{container_name}"}}',
            "memory": f'container_memory_usage_bytes{{name="{container_name}"}}',
            "network": f'container_network_receive_bytes_total{{name="{container_name}"}}',
        }
        
        results = {}
        for metric_name, query in queries.items():
            data = await self.query_prometheus(query)
            if data and data.get("result"):
                results[metric_name] = data["result"][0]["value"][1]
            else:
                results[metric_name] = 0
        
        return results

    async def get_system_metrics(self) -> SystemMetrics:
        cpu_query = '100 - (avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)'
        memory_query = '(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100'
        
        cpu_data = await self.query_prometheus(cpu_query)
        mem_data = await self.query_prometheus(memory_query)
        
        return SystemMetrics(
            timestamp=datetime.utcnow(),
            cpu_percent=float(cpu_data["result"][0]["value"][1]) if cpu_data and cpu_data.get("result") else 0.0,
            memory_percent=float(mem_data["result"][0]["value"][1]) if mem_data and mem_data.get("result") else 0.0,
        )

    async def get_all_metrics(self) -> Dict[str, Any]:
        return {
            "system": await self.get_system_metrics(),
            "timestamp": datetime.utcnow().isoformat(),
        }


class HealthChecker:
    def __init__(self, timeout: int = 30):
        self.timeout = timeout

    async def check_container_health(self, container_id: str, container_name: str, endpoint: str) -> HealthCheckResult:
        start_time = datetime.utcnow()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(endpoint)
                response_time = (datetime.utcnow() - start_time).total_seconds() * 1000
                
                return HealthCheckResult(
                    container_id=container_id,
                    container_name=container_name,
                    healthy=response.status_code == 200,
                    response_time_ms=response_time,
                    status_code=response.status_code,
                    checked_at=datetime.utcnow()
                )
        except Exception as e:
            return HealthCheckResult(
                container_id=container_id,
                container_name=container_name,
                healthy=False,
                error_message=str(e),
                checked_at=datetime.utcnow()
            )

    async def check_multiple_containers(self, containers: List[Dict[str, str]]) -> List[HealthCheckResult]:
        tasks = [
            self.check_container_health(c["id"], c["name"], c["health_endpoint"])
            for c in containers
        ]
        return await asyncio.gather(*tasks)
