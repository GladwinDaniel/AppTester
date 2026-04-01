#!/usr/bin/env python3
"""
Decision Engine v2 - LLM-Powered - ZEROHUM-CHAOS v2
Uses LLM reasoning (OpenAI or Gemini) instead of rigid rules.
Analyzes full system state, references incident memory, and produces
structured decisions with explanations.
"""

import json
import logging
import os
import time
from datetime import datetime
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

OPENAI_AVAILABLE = False
GEMINI_AVAILABLE = False

try:
    import openai
    OPENAI_AVAILABLE = True
except ImportError:
    logger.warning("openai not available")

try:
    import google.generativeai as genai
    GEMINI_AVAILABLE = True
except ImportError:
    logger.warning("google-generativeai not available")

from incident_store import IncidentStore
from anomaly_detector import AnomalyDetector

SYSTEM_PROMPT = """You are an expert Site Reliability Engineer (SRE) and autonomous operations AI.
You analyze system state, metrics, logs, and incident history to make recovery decisions.

You must respond with a JSON object containing:
{
    "reasoning": "Step-by-step analysis of the situation",
    "failure_type": "container_crash|health_degradation|resource_exhaustion|cascading_failure|anomaly",
    "severity": "low|medium|high|critical",
    "action": "none|restart|rollback|scale|isolate|circuit_break|investigate",
    "confidence": 0.0-1.0,
    "explanation": "Plain language explanation for humans",
    "runbook_suggestion": "Suggested operating procedure if this happens again"
}

Guidelines:
- If container is down, restart immediately (confidence > 0.9)
- If repeated failures after restart, consider rollback (confidence > 0.8)
- If anomaly detected but service healthy, monitor closely (action: investigate)
- If cascading failure pattern, isolate to prevent blast radius expansion
- Reference past incidents when patterns match
- Always explain your reasoning in plain language
- Prefer least-disruptive action first (restart > rollback > isolate)
"""

JSON_SUFFIX = "\n\nRespond ONLY with valid JSON. No markdown, no explanation outside the JSON."


class DecisionEngineV2:
    """
    LLM-powered decision engine that reasons about system state
    using full context instead of rigid threshold rules.
    Supports OpenAI and Google Gemini.
    """

    def __init__(self, incident_store: IncidentStore,
                 anomaly_detector: AnomalyDetector,
                 llm_provider: str = 'gemini',
                 llm_model: str = 'gemini-2.0-flash',
                 api_key: Optional[str] = None):
        self.incident_store = incident_store
        self.anomaly_detector = anomaly_detector
        self.llm_provider = llm_provider
        self.llm_model = llm_model
        self.decision_history: List[Dict] = []

        if llm_provider == 'gemini':
            self.api_key = api_key or os.getenv('GEMINI_API_KEY', '')
            self.llm_enabled = GEMINI_AVAILABLE and bool(self.api_key)
            if self.llm_enabled:
                genai.configure(api_key=self.api_key)
                self._gemini_model = genai.GenerativeModel(
                    model_name=self.llm_model,
                    generation_config={
                        "temperature": 0.1,
                        "max_output_tokens": 1000,
                        "response_mime_type": "application/json"
                    }
                )
        else:
            self.api_key = api_key or os.getenv('OPENAI_API_KEY', '')
            self.llm_enabled = OPENAI_AVAILABLE and bool(self.api_key)

        if self.llm_enabled:
            logger.info(f"Decision Engine v2 initialized with {llm_provider}/{llm_model}")
        else:
            logger.info("Decision Engine v2 initialized (rule-based fallback)")

    def analyze_and_decide(self, container: str, metrics: Dict,
                           container_status: Dict, health_check: Dict,
                           container_logs: str = '',
                           dependency_state: Optional[Dict] = None) -> Dict:
        start_time = time.time()

        anomaly_result = self.anomaly_detector.add_observation(container, metrics)

        similar_incidents = self.incident_store.get_similar_incidents(
            container, self._infer_failure_type(container_status, health_check)
        )
        successful_recoveries = self.incident_store.get_successful_recoveries(
            self._infer_failure_type(container_status, health_check)
        )
        failure_patterns = self.incident_store.get_failure_patterns(container, hours=24)

        context = self._build_context(
            container, metrics, container_status, health_check,
            container_logs, dependency_state, anomaly_result,
            similar_incidents, successful_recoveries, failure_patterns
        )

        if self.llm_enabled:
            decision = self._query_llm(context)
        else:
            decision = self._rule_based_fallback(context)

        decision['analysis_duration_ms'] = round((time.time() - start_time) * 1000, 1)
        decision['timestamp'] = datetime.utcnow().isoformat()
        decision['container'] = container
        decision['context'] = {
            'anomaly_detected': anomaly_result['is_anomaly'] if anomaly_result else False,
            'anomaly_severity': anomaly_result['severity'] if anomaly_result else 'none',
            'similar_incidents_count': len(similar_incidents),
            'successful_recovery_count': len(successful_recoveries)
        }

        incident_id = self.incident_store.record_incident({
            'container': container,
            'failure_type': decision.get('failure_type', 'unknown'),
            'severity': decision.get('severity', 'unknown'),
            'metrics_snapshot': metrics,
            'container_logs': container_logs[-2000:] if container_logs else '',
            'dependency_state': dependency_state or {},
            'decision': decision,
            'action_taken': decision.get('action', 'none'),
            'explanation': decision.get('explanation', '')
        })
        decision['incident_id'] = incident_id
        self.incident_store.record_decision(incident_id, decision)

        self.decision_history.append(decision)
        logger.info(f"[{container}] Decision: {decision['action']} "
                    f"(confidence={decision['confidence']}, "
                    f"type={decision.get('failure_type', '?')})")
        return decision

    def _build_context(self, container, metrics, container_status,
                       health_check, container_logs, dependency_state,
                       anomaly_result, similar_incidents, successful_recoveries,
                       failure_patterns) -> str:
        context_parts = [
            f"=== SYSTEM STATE ANALYSIS FOR {container.upper()} ===",
            f"Timestamp: {datetime.utcnow().isoformat()}",
            "",
            "--- Container Status ---",
            json.dumps(container_status, indent=2, default=str),
            "",
            "--- Health Check ---",
            json.dumps(health_check, indent=2, default=str),
            "",
            "--- Current Metrics ---",
            json.dumps(metrics, indent=2, default=str),
        ]

        if anomaly_result:
            context_parts += [
                "",
                "--- Anomaly Detection ---",
                f"Anomaly detected: {anomaly_result['is_anomaly']}",
                f"Anomaly score: {anomaly_result['anomaly_score']:.4f}",
                f"Severity: {anomaly_result['severity']}",
                f"Feature deviations: {json.dumps(anomaly_result.get('feature_deviations', {}), indent=2)}"
            ]

        if dependency_state:
            context_parts += ["", "--- Dependency State ---",
                              json.dumps(dependency_state, indent=2, default=str)]

        if container_logs:
            log_lines = container_logs.strip().split('\n')[-30:]
            context_parts += ["", "--- Recent Container Logs (last 30 lines) ---",
                              '\n'.join(log_lines)]

        if similar_incidents:
            context_parts += ["", f"--- Similar Past Incidents ({len(similar_incidents)} found) ---"]
            for inc in similar_incidents[:3]:
                context_parts.append(
                    f"  - {inc.get('timestamp', '?')}: {inc.get('failure_type', '?')} "
                    f"-> action={inc.get('action_taken', '?')}, "
                    f"outcome={inc.get('outcome', '?')}, "
                    f"duration={inc.get('recovery_duration_seconds', '?')}s"
                )

        if successful_recoveries:
            context_parts += ["", f"--- Successful Recovery Patterns ({len(successful_recoveries)} found) ---"]
            for rec in successful_recoveries[:3]:
                context_parts.append(
                    f"  - {rec.get('action_taken', '?')} worked in {rec.get('duration_seconds', '?')}s"
                )

        if failure_patterns.get('total_incidents', 0) > 0:
            context_parts += ["", f"--- Failure Patterns (last 24h, {failure_patterns['total_incidents']} incidents) ---"]
            for p in failure_patterns['patterns']:
                context_parts.append(
                    f"  - {p['failure_type']}: {p['count']}x, avg recovery: {p['avg_recovery_time']:.1f}s"
                )

        return '\n'.join(context_parts)

    def _query_llm(self, context: str) -> Dict:
        if self.llm_provider == 'gemini':
            return self._query_gemini(context)
        else:
            return self._query_openai(context)

    def _query_gemini(self, context: str) -> Dict:
        try:
            prompt = SYSTEM_PROMPT + JSON_SUFFIX + "\n\n" + context
            response = self._gemini_model.generate_content(prompt)
            content = response.text.strip()

            if content.startswith('```'):
                lines = content.split('\n')
                content = '\n'.join(lines[1:-1]) if len(lines) > 2 else content

            decision = json.loads(content)
            decision['llm_response'] = content
            decision['llm_model'] = self.llm_model
            decision['llm_provider'] = 'gemini'
            return decision

        except json.JSONDecodeError as e:
            logger.error(f"Gemini returned invalid JSON: {e}\nRaw: {content[:200]}")
            return self._rule_based_fallback(context)
        except Exception as e:
            logger.error(f"Gemini query failed: {e}")
            return self._rule_based_fallback(context)

    def _query_openai(self, context: str) -> Dict:
        try:
            import httpx
            client = openai.OpenAI(api_key=self.api_key, http_client=httpx.Client())

            response = client.chat.completions.create(
                model=self.llm_model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": context}
                ],
                temperature=0.1,
                max_tokens=1000,
                response_format={"type": "json_object"}
            )

            content = response.choices[0].message.content
            decision = json.loads(content)
            decision['llm_response'] = content
            decision['llm_model'] = self.llm_model
            decision['llm_provider'] = 'openai'
            decision['llm_tokens_used'] = response.usage.total_tokens if response.usage else 0
            return decision

        except json.JSONDecodeError as e:
            logger.error(f"OpenAI returned invalid JSON: {e}")
            return self._rule_based_fallback(context)
        except Exception as e:
            logger.error(f"OpenAI query failed: {e}")
            return self._rule_based_fallback(context)

    def _rule_based_fallback(self, context: str) -> Dict:
        if 'Container is DOWN' in context or 'running": false' in context:
            return {
                'reasoning': 'Container is not running. Immediate restart required.',
                'failure_type': 'container_crash',
                'severity': 'critical',
                'action': 'restart',
                'confidence': 0.95,
                'explanation': 'Container is down. Restarting to restore service.',
                'runbook_suggestion': 'Check container logs after restart. If repeated, investigate root cause.',
                'fallback': True
            }
        elif 'ANOMALY DETECTED' in context:
            return {
                'reasoning': 'Anomaly detected in metrics. Monitoring closely.',
                'failure_type': 'anomaly',
                'severity': 'medium',
                'action': 'investigate',
                'confidence': 0.7,
                'explanation': 'Metric anomaly detected but service may still be functional.',
                'runbook_suggestion': 'Monitor for 60s. If degradation continues, restart.',
                'fallback': True
            }
        elif 'unhealthy' in context.lower() or 'degraded' in context.lower():
            return {
                'reasoning': 'Health check failing. Service is degraded.',
                'failure_type': 'health_degradation',
                'severity': 'high',
                'action': 'restart',
                'confidence': 0.85,
                'explanation': 'Service health is degraded. Restarting container.',
                'runbook_suggestion': 'If restart fails 3 times, rollback to stable version.',
                'fallback': True
            }
        else:
            return {
                'reasoning': 'System appears healthy. Continuing monitoring.',
                'failure_type': 'none',
                'severity': 'none',
                'action': 'none',
                'confidence': 0.9,
                'explanation': 'All systems nominal.',
                'runbook_suggestion': 'No action needed.',
                'fallback': True
            }

    def _infer_failure_type(self, container_status: Dict, health_check: Dict) -> str:
        if not container_status.get('running', True):
            return 'container_crash'
        if not health_check.get('is_healthy', True):
            return 'health_degradation'
        return 'unknown'

    def record_outcome(self, incident_id: str, success: bool,
                       duration: float, final_status: str):
        self.incident_store.record_outcome(incident_id, {
            'success': success,
            'duration_seconds': duration,
            'final_status': final_status,
            'lessons_learned': 'Auto-recorded by decision engine'
        })

    def get_decision_history(self) -> List[Dict]:
        return self.decision_history.copy()

    def reset(self):
        self.decision_history.clear()
