#!/usr/bin/env python3
"""
Stable Application Service - ZEROHUM-CHAOS v2
Production-ready Flask app with OpenTelemetry instrumentation,
circuit breaker pattern, and comprehensive observability.
"""

from flask import Flask, jsonify, request
import logging
import sys
import os
import time
from datetime import datetime
from functools import wraps

app = Flask(__name__)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)


class CircuitBreaker:
    CLOSED = 'closed'
    OPEN = 'open'
    HALF_OPEN = 'half_open'

    def __init__(self, failure_threshold=5, recovery_timeout=30, name='default'):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.name = name
        self.state = self.CLOSED
        self.failure_count = 0
        self.last_failure_time = None
        self.success_count = 0

    def call(self, func, *args, **kwargs):
        if self.state == self.OPEN:
            if self.last_failure_time and \
               (time.time() - self.last_failure_time) > self.recovery_timeout:
                self.state = self.HALF_OPEN
                logger.info(f"Circuit breaker [{self.name}] -> HALF_OPEN")
            else:
                raise CircuitBreakerOpenError(f"Circuit breaker [{self.name}] is OPEN")
        try:
            result = func(*args, **kwargs)
            self._on_success()
            return result
        except Exception as e:
            self._on_failure()
            raise

    def _on_success(self):
        if self.state == self.HALF_OPEN:
            self.success_count += 1
            if self.success_count >= 3:
                self.state = self.CLOSED
                self.failure_count = 0
                self.success_count = 0
                logger.info(f"Circuit breaker [{self.name}] -> CLOSED (recovered)")
        else:
            self.failure_count = max(0, self.failure_count - 1)

    def _on_failure(self):
        self.failure_count += 1
        self.last_failure_time = time.time()
        if self.failure_count >= self.failure_threshold:
            self.state = self.OPEN
            logger.error(f"Circuit breaker [{self.name}] -> OPEN (threshold reached)")

    def get_state(self):
        return {
            'name': self.name,
            'state': self.state,
            'failure_count': self.failure_count,
            'failure_threshold': self.failure_threshold,
            'last_failure_time': self.last_failure_time
        }


class CircuitBreakerOpenError(Exception):
    pass


downstream_breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=15, name='downstream')
db_breaker = CircuitBreaker(failure_threshold=5, recovery_timeout=30, name='database')

otel_available = False
tracer = None
meter = None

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

    otel_endpoint = os.getenv('OTEL_EXPORTER_OTLP_ENDPOINT', 'http://otel-collector:4317')
    resource = Resource.create({"service.name": "app-stable", "service.version": "2.0.0"})
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=otel_endpoint, insecure=True))
    )
    trace.set_tracer_provider(tracer_provider)
    tracer = trace.get_tracer("app-stable")

    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=otel_endpoint, insecure=True),
        export_interval_millis=15000
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)
    meter = metrics.get_meter("app-stable")
    FlaskInstrumentor().instrument_app(app)
    otel_available = True
    logger.info("OpenTelemetry instrumentation enabled")
except Exception as e:
    logger.info(f"OpenTelemetry not available: {e}")

app_state = {
    'version': 'stable-v2.0',
    'status': 'healthy',
    'startup_time': datetime.utcnow().isoformat(),
    'requests_processed': 0,
    'healthy_responses': 0,
}


def trace_function(span_name):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if tracer:
                with tracer.start_as_current_span(span_name):
                    return func(*args, **kwargs)
            return func(*args, **kwargs)
        return wrapper
    return decorator


@app.route('/health', methods=['GET'])
@trace_function('health_check')
def health_check():
    app_state['requests_processed'] += 1
    app_state['healthy_responses'] += 1
    uptime = (datetime.utcnow() - datetime.fromisoformat(app_state['startup_time'])).total_seconds()
    return jsonify({
        'status': 'healthy',
        'version': app_state['version'],
        'timestamp': datetime.utcnow().isoformat(),
        'uptime_seconds': uptime,
        'circuit_breakers': {
            'downstream': downstream_breaker.get_state(),
            'database': db_breaker.get_state()
        }
    }), 200


@app.route('/metrics', methods=['GET'])
@trace_function('metrics')
def metrics():
    uptime = (datetime.utcnow() - datetime.fromisoformat(app_state['startup_time'])).total_seconds()
    return jsonify({
        'version': app_state['version'],
        'total_requests': app_state['requests_processed'],
        'healthy_responses': app_state['healthy_responses'],
        'error_rate': 0.0,
        'uptime_seconds': uptime,
        'circuit_breakers': {
            'downstream': downstream_breaker.get_state(),
            'database': db_breaker.get_state()
        }
    }), 200


@app.route('/dependency/health', methods=['GET'])
@trace_function('dependency_check')
def dependency_health():
    try:
        result = downstream_breaker.call(lambda: {'status': 'ok'})
        return jsonify({'dependency': 'downstream', 'status': 'healthy', 'result': result}), 200
    except CircuitBreakerOpenError:
        return jsonify({
            'dependency': 'downstream',
            'status': 'circuit_open',
            'message': 'Downstream dependency circuit breaker is open'
        }), 503


@app.route('/circuit-breakers', methods=['GET'])
def circuit_breakers():
    return jsonify({
        'downstream': downstream_breaker.get_state(),
        'database': db_breaker.get_state()
    }), 200


@app.route('/circuit-breakers/<name>/trip', methods=['POST'])
def trip_breaker(name):
    breaker = downstream_breaker if name == 'downstream' else db_breaker if name == 'database' else None
    if not breaker:
        return jsonify({'error': f'Unknown breaker: {name}'}), 404
    breaker.state = CircuitBreaker.OPEN
    breaker.failure_count = breaker.failure_threshold
    breaker.last_failure_time = time.time()
    return jsonify({'tripped': name, 'state': 'open'}), 200


@app.route('/circuit-breakers/<name>/reset', methods=['POST'])
def reset_breaker(name):
    breaker = downstream_breaker if name == 'downstream' else db_breaker if name == 'database' else None
    if not breaker:
        return jsonify({'error': f'Unknown breaker: {name}'}), 404
    breaker.state = CircuitBreaker.CLOSED
    breaker.failure_count = 0
    return jsonify({'reset': name, 'state': 'closed'}), 200


@app.route('/info', methods=['GET'])
def info():
    return jsonify({
        'name': 'ZEROHUM-CHAOS Stable Application',
        'version': app_state['version'],
        'description': 'Production-ready service with circuit breakers and OpenTelemetry',
        'status': app_state['status'],
        'environment': os.getenv('ENVIRONMENT', 'production'),
        'otel_enabled': otel_available
    }), 200


@app.route('/', methods=['GET'])
def index():
    app_state['requests_processed'] += 1
    return jsonify({
        'message': 'ZEROHUM-CHAOS Stable Application v2 Running',
        'status': 'online',
        'version': app_state['version']
    }), 200


@app.route('/ready', methods=['GET'])
def readiness():
    return jsonify({'ready': True}), 200


@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404


@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Internal server error: {error}")
    return jsonify({'error': 'Internal server error'}), 500


if __name__ == '__main__':
    logger.info(f"Starting ZEROHUM-CHAOS Stable Application v{app_state['version']}")
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
