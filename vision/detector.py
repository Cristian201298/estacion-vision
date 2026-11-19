from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from typing import Any

import cv2

logger = logging.getLogger(__name__)


@dataclass
class DetectionResult:
    label: str
    code: int
    confidence: int
    is_mock: bool = False


class VisionDetector:
    """Captura frames de cámara y clasifica piezas con Roboflow o en modo simulado."""

    def __init__(
        self,
        camera_source: int | str,
        width: int,
        height: int,
        warmup_frames: int,
        mock_mode: bool,
        api_url: str,
        api_key: str,
        model_id: str,
        confidence_threshold: float,
        labels_map: dict[str, int],
    ) -> None:
        self.camera_source = camera_source
        self.width = width
        self.height = height
        self.warmup_frames = max(0, int(warmup_frames))
        self.mock_mode = bool(mock_mode)
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        self.model_id = model_id
        self.confidence_threshold = float(confidence_threshold)
        self.labels_map = {k.strip().lower(): int(v) for k, v in labels_map.items()}
        self._cap: cv2.VideoCapture | None = None
        self._rf_client: Any = None

        if not self.mock_mode:
            self._init_roboflow()

    def _init_roboflow(self) -> None:
        try:
            from inference_sdk import InferenceHTTPClient

            self._rf_client = InferenceHTTPClient(
                api_url=self.api_url,
                api_key=self.api_key,
            )
            logger.info("Cliente Roboflow inicializado para modelo: %s", self.model_id)
        except Exception as exc:
            logger.error("No se pudo inicializar InferenceHTTPClient de Roboflow: %s", exc)
            raise

    def open_camera(self) -> bool:
        """Abre y configura la cámara si no está en modo simulación."""
        if self.mock_mode:
            return True
        try:
            if self._cap is not None and self._cap.isOpened():
                return True
            self._cap = cv2.VideoCapture(self.camera_source)
            if not self._cap.isOpened():
                logger.error("No se pudo abrir la cámara (%s)", self.camera_source)
                return False
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            return True
        except Exception as exc:
            logger.error("Error al abrir cámara: %s", exc)
            return False

    def close_camera(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None

    def capture_frame(self):
        """Descarta frames en buffer y captura el frame actual."""
        if not self.open_camera() or self._cap is None:
            return None
        frame = None
        for _ in range(self.warmup_frames + 1):
            ok, current = self._cap.read()
            if ok and current is not None:
                frame = current
        if frame is None:
            logger.error("Falló la captura de frame desde la cámara")
        return frame

    def _run_mock_inference(self) -> DetectionResult:
        """Simula una clasificación de las 5 etiquetas mientras no hay pesos entrenados."""
        candidates = list(self.labels_map.items())
        if not candidates:
            return DetectionResult(label="vacio", code=0, confidence=99, is_mock=True)
        chosen_label, chosen_code = random.choice(candidates)
        conf_pct = random.randint(82, 99)
        return DetectionResult(
            label=chosen_label,
            code=chosen_code,
            confidence=conf_pct,
            is_mock=True,
        )

    def _parse_roboflow_response(self, response: dict[str, Any]) -> DetectionResult | None:
        """Extrae la predicción principal con mayor confianza y la mapea a código 0..4."""
        predictions = response.get("predictions") or []
        best_pred: dict[str, Any] | None = None
        best_conf: float = -1.0

        for pred in predictions:
            conf = float(pred.get("confidence", 0.0))
            if conf >= self.confidence_threshold and conf > best_conf:
                best_conf = conf
                best_pred = pred

        if best_pred is None:
            # Si no hay detección sobre el umbral, se asume pallet vacío (código 0) si está mapeado
            if "vacio" in self.labels_map:
                return DetectionResult(
                    label="vacio",
                    code=self.labels_map["vacio"],
                    confidence=int(round(max(0.0, best_conf) * 100)),
                    is_mock=False,
                )
            return None

        raw_class = str(best_pred.get("class", "")).strip().lower()
        if raw_class not in self.labels_map:
            logger.warning("Etiqueta '%s' no encontrada en labels_map", raw_class)
            return None

        return DetectionResult(
            label=raw_class,
            code=self.labels_map[raw_class],
            confidence=int(round(best_conf * 100)),
            is_mock=False,
        )

    def inspect(self) -> DetectionResult | None:
        """Ejecuta una inspección completa (simulada o con Roboflow)."""
        if self.mock_mode:
            result = self._run_mock_inference()
            logger.info(
                "[MOCK] Detectado '%s' (código=%d, confianza=%d%%)",
                result.label,
                result.code,
                result.confidence,
            )
            return result

        if self._rf_client is None:
            self._init_roboflow()

        frame = self.capture_frame()
        if frame is None:
            return None

        try:
            response = self._rf_client.infer(frame, model_id=self.model_id)
            if not isinstance(response, dict):
                logger.error("Respuesta inesperada de Roboflow: %s", type(response))
                return None
            result = self._parse_roboflow_response(response)
            if result is None:
                return None
            logger.info(
                "Roboflow detectó '%s' (código=%d, confianza=%d%%)",
                result.label,
                result.code,
                result.confidence,
            )
            return result
        except Exception as exc:
            logger.error("Error durante inferencia en Roboflow: %s", exc)
            return None
