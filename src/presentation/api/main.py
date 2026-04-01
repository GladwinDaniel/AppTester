from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
import asyncio
import json
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..'))

from application.chaos_engine import ChaosEngine, RecoveryExecutor
from application.decision_engine import DecisionEngine
from infrastructure.monitoring import MetricsCollector, HealthChecker
from domain.entities import (
    ChaosExperiment, ChaosScenario, ExperimentStatus,
    RecoveryAction, HealthStatus, SystemMetrics
)


app = FastAPI(
    title="AppTester Pro",
    description="Modern Chaos Engineering & Self-Healing Platform",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

chaos_engine = ChaosEngine()
recovery_executor = RecoveryExecutor()
decision_engine = DecisionEngine()
metrics_collector = MetricsCollector()
health_checker = HealthChecker()

active_websockets: List[WebSocket] = []


class ExperimentCreate(BaseModel):
    name: str
    scenario: ChaosScenario
    target_container: str
    duration_seconds: int = 60


class RecoveryRequest(BaseModel):
    action: RecoveryAction
    target: str
    replicas: Optional[int] = 1
    version: Optional[str] = None


@app.get("/")
async def root():
    return {
        "name": "AppTester Pro",
        "version": "2.0.0",
        "status": "running",
        "timestamp": datetime.utcnow().isoformat()
    }


@app.get("/health")
async def health():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


@app.get("/api/v1/metrics")
async def get_metrics():
    metrics = await metrics_collector.get_system_metrics()
    return {
        "timestamp": metrics.timestamp.isoformat(),
        "cpu_percent": metrics.cpu_percent,
        "memory_percent": metrics.memory_percent,
        "memory_used_mb": metrics.memory_used_mb,
        "disk_percent": metrics.disk_percent
    }


@app.get("/api/v1/decision")
async def get_decision():
    metrics = await metrics_collector.get_system_metrics()
    decision = decision_engine.analyze_and_decide(metrics, [])
    return decision


@app.get("/api/v1/decisions/history")
async def get_decision_history(limit: int = 100):
    return {"decisions": decision_engine.get_decision_history(limit)}


@app.post("/api/v1/experiments")
async def create_experiment(experiment: ExperimentCreate):
    exp = ChaosExperiment(
        name=experiment.name,
        scenario=experiment.scenario,
        target_container=experiment.target_container,
        duration_seconds=experiment.duration_seconds
    )
    
    result = await chaos_engine.run_experiment(exp)
    
    await broadcast_event({
        "type": "experiment_update",
        "data": {
            "id": str(result.id),
            "status": result.status.value,
            "name": result.name
        }
    })
    
    return {
        "id": str(result.id),
        "status": result.status.value,
        "name": result.name,
        "scenario": result.scenario.value,
        "created_at": result.created_at.isoformat()
    }


@app.get("/api/v1/experiments")
async def list_experiments():
    experiments = chaos_engine.get_active_experiments()
    return {
        "experiments": [
            {
                "id": str(e.id),
                "name": e.name,
                "scenario": e.scenario.value,
                "status": e.status.value,
                "target": e.target_container
            }
            for e in experiments
        ]
    }


@app.post("/api/v1/recovery")
async def execute_recovery(request: RecoveryRequest):
    result = await recovery_executor.execute_recovery(
        action=request.action,
        target=request.target,
        replicas=request.replicas,
        version=request.version
    )
    
    await broadcast_event({
        "type": "recovery_executed",
        "data": {
            "action": result.action.value,
            "success": result.success,
            "message": result.message
        }
    })
    
    return {
        "action": result.action.value,
        "success": result.success,
        "message": result.message,
        "retry_count": result.retry_count
    }


@app.get("/api/v1/circuit-breakers")
async def get_circuit_breakers():
    return {
        "circuit_breakers": {
            name: {
                "state": cb.state.value,
                "failure_count": cb.failure_count,
                "threshold": cb.threshold
            }
            for name, cb in decision_engine.circuit_breakers.items()
        }
    }


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_websockets.append(websocket)
    
    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            
            if message.get("type") == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
            elif message.get("type") == "subscribe":
                await websocket.send_text(json.dumps({
                    "type": "subscribed",
                    "channels": message.get("channels", ["all"])
                }))
    except WebSocketDisconnect:
        active_websockets.remove(websocket)


async def broadcast_event(event: dict):
    disconnected = []
    for ws in active_websockets:
        try:
            await ws.send_text(json.dumps(event))
        except:
            disconnected.append(ws)
    
    for ws in disconnected:
        active_websockets.remove(ws)


async def periodic_monitoring():
    while True:
        try:
            metrics = await metrics_collector.get_system_metrics()
            decision = decision_engine.analyze_and_decide(metrics, [])
            
            await broadcast_event({
                "type": "metrics_update",
                "data": {
                    "timestamp": datetime.utcnow().isoformat(),
                    "cpu_percent": metrics.cpu_percent,
                    "memory_percent": metrics.memory_percent,
                    "health_status": decision["health_status"]
                }
            })
        except Exception:
            pass
        
        await asyncio.sleep(10)


@app.on_event("startup")
async def startup():
    asyncio.create_task(periodic_monitoring())


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={
            "error": str(exc),
            "timestamp": datetime.utcnow().isoformat()
        }
    )
