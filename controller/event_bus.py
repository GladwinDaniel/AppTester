#!/usr/bin/env python3
"""
Event Bus - ZEROHUM-CHAOS v2
Redis pub/sub based event-driven architecture.
Replaces polling with real-time event notifications for near-zero detection latency.
"""

import json
import logging
import threading
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning("redis not available, falling back to in-memory events")

CHANNELS = {
    'health_events': 'zerohum:health',
    'chaos_events': 'zerohum:chaos',
    'recovery_events': 'zerohum:recovery',
    'anomaly_events': 'zerohum:anomaly',
    'decision_events': 'zerohum:decision',
    'system_events': 'zerohum:system'
}


class EventBus:
    """
    Event-driven communication layer using Redis pub/sub.
    Services emit events, controller subscribes and reacts instantly.
    """

    def __init__(self, redis_url: str = 'redis://redis:6379/0'):
        self.redis_url = redis_url
        self._subscribers: Dict[str, List[Callable]] = {}
        self._running = False
        self._threads: List[threading.Thread] = []
        self._in_memory_queue: Dict[str, List[Dict]] = {}
        self._use_redis = False

        if REDIS_AVAILABLE:
            try:
                self._redis_client = redis.from_url(redis_url, decode_responses=True)
                self._redis_client.ping()
                self._use_redis = True
                logger.info(f"Event Bus connected to Redis at {redis_url}")
            except Exception as e:
                logger.warning(f"Redis not available ({e}), using in-memory fallback")
                self._redis_client = None
        else:
            self._redis_client = None

        if not self._use_redis:
            for channel_name in CHANNELS:
                self._in_memory_queue[channel_name] = []
            logger.info("Event Bus using in-memory fallback")

    def publish(self, channel: str, event: Dict):
        event['timestamp'] = event.get('timestamp', datetime.utcnow().isoformat())
        event['channel'] = channel

        if self._use_redis:
            try:
                redis_channel = CHANNELS.get(channel, channel)
                self._redis_client.publish(redis_channel, json.dumps(event))
            except Exception as e:
                logger.error(f"Failed to publish event: {e}")
        else:
            if channel not in self._in_memory_queue:
                self._in_memory_queue[channel] = []
            self._in_memory_queue[channel].append(event)
            if len(self._in_memory_queue[channel]) > 1000:
                self._in_memory_queue[channel] = self._in_memory_queue[channel][-500:]

            for callback in self._subscribers.get(channel, []):
                try:
                    callback(event)
                except Exception as e:
                    logger.error(f"Subscriber callback error: {e}")

    def subscribe(self, channel: str, callback: Callable):
        if channel not in self._subscribers:
            self._subscribers[channel] = []
        self._subscribers[channel].append(callback)

        if self._use_redis and self._running:
            self._start_subscription_thread(channel)

    def start(self):
        self._running = True
        if self._use_redis:
            for channel in self._subscribers:
                self._start_subscription_thread(channel)
        logger.info("Event Bus started")

    def _start_subscription_thread(self, channel: str):
        def _subscriber_loop():
            try:
                pubsub = self._redis_client.pubsub()
                redis_channel = CHANNELS.get(channel, channel)
                pubsub.subscribe(redis_channel)

                while self._running:
                    message = pubsub.get_message(timeout=1.0)
                    if message and message['type'] == 'message':
                        try:
                            event = json.loads(message['data'])
                            for callback in self._subscribers.get(channel, []):
                                callback(event)
                        except Exception as e:
                            logger.error(f"Error processing message: {e}")
            except Exception as e:
                logger.error(f"Subscriber thread error for {channel}: {e}")

        thread = threading.Thread(target=_subscriber_loop, daemon=True)
        thread.start()
        self._threads.append(thread)

    def emit_health_event(self, container: str, status: str, metrics: Dict):
        self.publish('health_events', {
            'type': 'health_check',
            'container': container,
            'status': status,
            'metrics': metrics
        })

    def emit_anomaly_event(self, container: str, anomaly: Dict):
        self.publish('anomaly_events', {
            'type': 'anomaly_detected',
            'container': container,
            'anomaly': anomaly
        })

    def emit_chaos_event(self, action: str, target: str, success: bool):
        self.publish('chaos_events', {
            'type': 'chaos_injection',
            'action': action,
            'target': target,
            'success': success
        })

    def emit_recovery_event(self, action: str, container: str, success: bool, duration: float):
        self.publish('recovery_events', {
            'type': 'recovery_action',
            'action': action,
            'container': container,
            'success': success,
            'duration_seconds': duration
        })

    def emit_decision_event(self, container: str, decision: Dict):
        self.publish('decision_events', {
            'type': 'decision_made',
            'container': container,
            'decision': decision
        })

    def get_recent_events(self, channel: str, limit: int = 50) -> List[Dict]:
        if not self._use_redis:
            return self._in_memory_queue.get(channel, [])[-limit:]
        return []

    def stop(self):
        self._running = False
        for thread in self._threads:
            thread.join(timeout=2)
        self._threads.clear()
        logger.info("Event Bus stopped")
