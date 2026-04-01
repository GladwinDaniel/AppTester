#!/usr/bin/env python3
"""
Anomaly Detection Engine - ZEROHUM-CHAOS v2
Uses scikit-learn Isolation Forest for predictive failure detection.
Detects deviations from baseline BEFORE they cross static thresholds.
"""

import numpy as np
import logging
import json
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from collections import deque

logger = logging.getLogger(__name__)

try:
    from sklearn.ensemble import IsolationForest
    from sklearn.preprocessing import StandardScaler
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False
    logger.warning("scikit-learn not available, anomaly detection disabled")


class AnomalyDetector:
    """
    Predictive anomaly detection using Isolation Forest.
    Learns normal behavior patterns and detects deviations early.
    """

    def __init__(self, contamination: float = 0.1, window_size: int = 100):
        """
        Args:
            contamination: Expected proportion of anomalies (0.0-0.5)
            window_size: Number of data points to keep in sliding window
        """
        if not SKLEARN_AVAILABLE:
            raise ImportError("scikit-learn is required for anomaly detection")

        self.contamination = contamination
        self.window_size = window_size

        self.models: Dict[str, IsolationForest] = {}
        self.scalers: Dict[str, StandardScaler] = {}
        self.data_windows: Dict[str, deque] = {}
        self.baselines: Dict[str, Dict] = {}
        self.training_samples: Dict[str, int] = {}

        self.min_training_samples = 30
        self.feature_names = [
            'cpu_usage', 'memory_usage', 'response_time_ms',
            'error_rate', 'request_rate', 'health_check_failures',
            'uptime_seconds'
        ]

        logger.info("Anomaly Detector initialized (Isolation Forest)")

    def _get_key(self, container: str) -> str:
        return container

    def add_observation(self, container: str, metrics: Dict) -> Optional[Dict]:
        """
        Add a new metrics observation and check for anomalies.

        Args:
            container: Container name
            metrics: Dict with feature values

        Returns:
            Anomaly result dict if model is trained, None if still collecting baseline
        """
        key = self._get_key(container)

        if key not in self.data_windows:
            self.data_windows[key] = deque(maxlen=self.window_size)
            self.training_samples[key] = 0

        features = self._extract_features(metrics)
        self.data_windows[key].append(features)
        self.training_samples[key] += 1

        if self.training_samples[key] < self.min_training_samples:
            if self.training_samples[key] % 10 == 0:
                logger.info(f"[{container}] Collecting baseline: {self.training_samples[key]}/{self.min_training_samples}")
            return None

        if key not in self.models or self.training_samples[key] % 50 == 0:
            self._train_model(key, container)

        return self._predict(key, container, features, metrics)

    def _extract_features(self, metrics: Dict) -> np.ndarray:
        return np.array([
            metrics.get('cpu_usage', 0.0),
            metrics.get('memory_usage', 0.0),
            metrics.get('response_time_ms', 0.0),
            metrics.get('error_rate', 0.0),
            metrics.get('request_rate', 0.0),
            metrics.get('health_check_failures', 0),
            metrics.get('uptime_seconds', 0.0)
        ], dtype=np.float64)

    def _train_model(self, key: str, container: str):
        data = np.array(list(self.data_windows[key]))

        scaler = StandardScaler()
        scaled_data = scaler.fit_transform(data)

        model = IsolationForest(
            contamination=self.contamination,
            n_estimators=100,
            max_samples='auto',
            random_state=42,
            n_jobs=-1
        )
        model.fit(scaled_data)

        self.models[key] = model
        self.scalers[key] = scaler
        self.baselines[key] = {
            'mean': data.mean(axis=0).tolist(),
            'std': data.std(axis=0).tolist(),
            'min': data.min(axis=0).tolist(),
            'max': data.max(axis=0).tolist(),
            'sample_count': len(data),
            'updated_at': datetime.utcnow().isoformat()
        }

        logger.info(f"[{container}] Model trained on {len(data)} samples")

    def _predict(self, key: str, container: str,
                 features: np.ndarray, raw_metrics: Dict) -> Dict:
        model = self.models[key]
        scaler = self.scalers[key]

        scaled = scaler.transform(features.reshape(1, -1))
        prediction = model.predict(scaled)[0]
        anomaly_score = model.score_samples(scaled)[0]

        is_anomaly = prediction == -1
        severity = self._calculate_severity(anomaly_score, features, key)

        feature_deviations = {}
        baseline = self.baselines.get(key, {})
        if baseline:
            for i, name in enumerate(self.feature_names):
                mean = baseline['mean'][i]
                std = max(baseline['std'][i], 0.001)
                z_score = abs(features[i] - mean) / std
                if z_score > 2.0:
                    feature_deviations[name] = {
                        'value': float(features[i]),
                        'baseline_mean': float(mean),
                        'z_score': float(z_score),
                        'deviation_pct': float(((features[i] - mean) / mean * 100) if mean != 0 else 0)
                    }

        result = {
            'timestamp': datetime.utcnow().isoformat(),
            'container': container,
            'is_anomaly': is_anomaly,
            'anomaly_score': float(anomaly_score),
            'severity': severity,
            'feature_deviations': feature_deviations,
            'prediction': 'anomaly' if is_anomaly else 'normal',
            'confidence': float(abs(anomaly_score)),
            'model_samples': self.training_samples.get(key, 0)
        }

        if is_anomaly:
            logger.warning(
                f"[{container}] ANOMALY DETECTED - score={anomaly_score:.4f}, "
                f"severity={severity}, deviations={list(feature_deviations.keys())}"
            )

        return result

    def _calculate_severity(self, anomaly_score: float, features: np.ndarray,
                           key: str) -> str:
        if anomaly_score > -0.1:
            return 'none'
        elif anomaly_score > -0.3:
            return 'low'
        elif anomaly_score > -0.5:
            return 'medium'
        elif anomaly_score > -0.7:
            return 'high'
        else:
            return 'critical'

    def get_baseline(self, container: str) -> Optional[Dict]:
        key = self._get_key(container)
        return self.baselines.get(key)

    def get_model_status(self) -> Dict:
        status = {}
        for key in self.data_windows:
            status[key] = {
                'samples_collected': self.training_samples.get(key, 0),
                'model_trained': key in self.models,
                'baseline': self.baselines.get(key)
            }
        return status

    def reset(self, container: Optional[str] = None):
        if container:
            key = self._get_key(container)
            self.models.pop(key, None)
            self.scalers.pop(key, None)
            self.data_windows.pop(key, None)
            self.baselines.pop(key, None)
            self.training_samples.pop(key, None)
        else:
            self.models.clear()
            self.scalers.clear()
            self.data_windows.clear()
            self.baselines.clear()
            self.training_samples.clear()
        logger.info(f"Anomaly detector reset{'for ' + container if container else ''}")
