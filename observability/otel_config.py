#!/usr/bin/env python3
"""
OpenTelemetry Configuration - ZEROHUM-CHAOS v2
Unified observability: metrics, traces, and logs through one pipeline.
"""

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

OTEL_ENDPOINT = os.getenv('OTEL_EXPORTER_OTLP_ENDPOINT', 'http://otel-collector:4317')
SERVICE_NAME = os.getenv('OTEL_SERVICE_NAME', 'zerohum-unknown')


def setup_telemetry(service_name: str = SERVICE_NAME) -> dict:
    """
    Initialize OpenTelemetry tracing and metrics for a service.
    Returns dict with tracer and meter if available.
    """
    try:
        from opentelemetry import trace, metrics
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.instrumentation.flask import FlaskInstrumentor
        from opentelemetry.instrumentation.requests import RequestsInstrumentor

        resource = Resource.create({
            "service.name": service_name,
            "service.version": "2.0.0",
            "deployment.environment": os.getenv('ENVIRONMENT', 'production')
        })

        # Traces
        tracer_provider = TracerProvider(resource=resource)
        otlp_span_exporter = OTLPSpanExporter(endpoint=OTEL_ENDPOINT, insecure=True)
        tracer_provider.add_span_processor(BatchSpanProcessor(otlp_span_exporter))
        trace.set_tracer_provider(tracer_provider)
        tracer = trace.get_tracer(service_name)

        # Metrics
        metric_reader = PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=OTEL_ENDPOINT, insecure=True),
            export_interval_millis=15000
        )
        meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
        metrics.set_meter_provider(meter_provider)
        meter = metrics.get_meter(service_name)

        # Auto-instrument
        RequestsInstrumentor().instrument()

        logger.info(f"OpenTelemetry initialized for {service_name} -> {OTEL_ENDPOINT}")
        return {
            'tracer': tracer,
            'meter': meter,
            'tracer_provider': tracer_provider,
            'meter_provider': meter_provider,
            'available': True
        }

    except ImportError as e:
        logger.warning(f"OpenTelemetry not available: {e}")
        return {'tracer': None, 'meter': None, 'available': False}
    except Exception as e:
        logger.warning(f"OpenTelemetry setup failed: {e}")
        return {'tracer': None, 'meter': None, 'available': False}


def instrument_flask_app(app, telemetry: dict):
    """Instrument a Flask app with OpenTelemetry."""
    if not telemetry.get('available'):
        return

    try:
        from opentelemetry.instrumentation.flask import FlaskInstrumentor
        FlaskInstrumentor().instrument_app(app)
        logger.info("Flask app instrumented with OpenTelemetry")
    except Exception as e:
        logger.warning(f"Flask instrumentation failed: {e}")


class SLOTracker:
    """
    SLO tracking and error budget burn rate calculation.
    This is what real SREs monitor.
    """

    def __init__(self, slo_target: float = 0.999, window_days: int = 30):
        """
        Args:
            slo_target: SLO target (e.g., 0.999 = 99.9% availability)
            window_days: SLO evaluation window in days
        """
        self.slo_target = slo_target
        self.window_days = window_days
        self.window_seconds = window_days * 86400
        self.error_budget = 1.0 - slo_target
        self.total_requests = 0
        self.successful_requests = 0
        self.error_budget_consumed = 0.0
        self.burn_rate_history = []

    def record_request(self, success: bool):
        self.total_requests += 1
        if success:
            self.successful_requests += 1

        if self.total_requests > 0:
            current_availability = self.successful_requests / self.total_requests
            current_error_rate = 1.0 - current_availability
            if self.error_budget > 0:
                self.error_budget_consumed = min(current_error_rate / self.error_budget, 1.0)

    def get_status(self) -> dict:
        if self.total_requests == 0:
            return {
                'slo_target': self.slo_target,
                'current_availability': 1.0,
                'error_budget_remaining': self.error_budget,
                'error_budget_consumed_pct': 0.0,
                'burn_rate': 0.0,
                'status': 'no_data',
                'total_requests': 0
            }

        availability = self.successful_requests / self.total_requests
        budget_remaining = max(1.0 - self.error_budget_consumed, 0.0)

        if self.error_budget_consumed > 0.9:
            status = 'critical'
        elif self.error_budget_consumed > 0.5:
            status = 'warning'
        elif self.error_budget_consumed > 0.25:
            status = 'elevated'
        else:
            status = 'healthy'

        return {
            'slo_target': self.slo_target,
            'current_availability': round(availability, 6),
            'error_budget_remaining': round(budget_remaining, 6),
            'error_budget_consumed_pct': round(self.error_budget_consumed * 100, 2),
            'burn_rate': round(self.error_budget_consumed / max(self.window_days, 1), 4),
            'status': status,
            'total_requests': self.total_requests,
            'successful_requests': self.successful_requests,
            'failed_requests': self.total_requests - self.successful_requests
        }

    def reset(self):
        self.total_requests = 0
        self.successful_requests = 0
        self.error_budget_consumed = 0.0
