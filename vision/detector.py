from __future__ import annotations

import base64
import logging
import platform
import random
import unicodedata
from dataclasses import dataclass
from typing import Any

import cv2
from inference_sdk import InferenceHTTPClient

logger = logging.getLogger("vision.detector")


def _norm_label(text: str) -> str:
    s = str(text or "").strip().lower()
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return s.replace(" ", "_")


@dataclass
class DetectionResult:
    label: str
    code: int
    confidence: float
    is_mock: bool = False


class VisionDetector:
    """Captura un frame y consulta el workflow de Roboflow bajo demanda (o simula)."""

    def __init__(
        self,
        camera_source: int | str = 0,
        width: int = 1280,
        height: int = 720,
        warmup_frames: int = 3,
        mock_mode: bool = False,
        api_url: str = "https://detect.roboflow.com",
        api_key: str = "",
        workspace_name: str = "",
        workflow_id: str = "",
        model_id: str = "",
        confidence_threshold: float = 0.65,
        labels_map: dict[str, int] | None = None,
    ) -> None:
        self.camera_source = camera_source
        self.width = width
        self.height = height
        self.warmup_frames = warmup_frames
        self.mock_mode = mock_mode
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        self.workspace_name = workspace_name
        self.workflow_id = workflow_id
        self.model_id = model_id
        self.confidence_threshold = confidence_threshold
        raw_map = labels_map or {
            "vacio": 0,
            "cilindro_ok": 1,
            "cilindro_danado": 2,
            "rectangulo_ok": 3,
            "rectangulo_danado": 4,
        }
        self.labels_map = {_norm_label(k): v for k, v in raw_map.items()}

        self._cap: cv2.VideoCapture | None = None
        self._client: InferenceHTTPClient | None = None
        self.camera_connected: bool = False
        self.camera_error: str = "Sin inicializar"

        if not self.mock_mode:
            if not self.api_key:
                raise ValueError("Falta roboflow.api_key en config.yaml para modo real.")
            if not self.workspace_name or not self.workflow_id:
                raise ValueError(
                    "Faltan roboflow.workspace_name o roboflow.workflow_id en config.yaml."
                )
            self._client = InferenceHTTPClient(
                api_url=self.api_url,
                api_key=self.api_key,
            )

    def _try_open_with_backend(self, src: int | str, backend: int | None) -> cv2.VideoCapture | None:
        cap = cv2.VideoCapture(src, backend) if backend is not None else cv2.VideoCapture(src)
        if not cap.isOpened():
            cap.release()
            return None

        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        ok, frame = cap.read()
        if not ok or frame is None:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            ok, frame = cap.read()

        if not ok or frame is None:
            cap.release()
            return None

        return cap

    def _open_camera(self) -> cv2.VideoCapture:
        if self._cap is None or not self._cap.isOpened():
            src_str = str(self.camera_source).strip()
            src: int | str = int(src_str) if src_str.isdigit() else self.camera_source

            backends: list[int | None] = (
                [cv2.CAP_DSHOW, cv2.CAP_MSMF, None]
                if platform.system() == "Windows" and isinstance(src, int)
                else [None]
            )

            cap: cv2.VideoCapture | None = None
            for bk in backends:
                cap = self._try_open_with_backend(src, bk)
                if cap is not None:
                    break

            if cap is None:
                self.camera_connected = False
                self.camera_error = f"No se pudo abrir camara ({self.camera_source})"
                raise RuntimeError(self.camera_error)

            for _ in range(max(0, self.warmup_frames)):
                cap.read()

            self._cap = cap
            self.camera_connected = True
            self.camera_error = ""
            actual_w = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            actual_h = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            logger.info("Camara abierta (%s) a %dx%d", self.camera_source, actual_w, actual_h)
        return self._cap

    def close_camera(self) -> None:
        if self._cap is not None and self._cap.isOpened():
            self._cap.release()
        self._cap = None
        self.camera_connected = False

    def capture_frame(self) -> Any:
        try:
            cap = self._open_camera()
            ok, frame = cap.read()
            if not ok or frame is None:
                self.close_camera()
                self.camera_error = f"Camara ({self.camera_source}) dejo de entregar frames"
                raise RuntimeError(self.camera_error)
            self.camera_connected = True
            self.camera_error = ""
            return frame
        except Exception as exc:
            self.camera_connected = False
            self.camera_error = str(exc)
            raise

    @staticmethod
    def _extract_predictions(payload: Any) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        if isinstance(payload, dict):
            if "class" in payload and "confidence" in payload:
                found.append(payload)
            for val in payload.values():
                found.extend(VisionDetector._extract_predictions(val))
        elif isinstance(payload, list):
            for item in payload:
                found.extend(VisionDetector._extract_predictions(item))
        return found

    def _infer_workflow(self, frame: Any) -> tuple[str, float]:
        assert self._client is not None
        # Reducir copia a max 640px de ancho para acelerar el envio HTTPS a Roboflow
        h, w = frame.shape[:2]
        send_frame = frame
        if w > 640:
            scale = 640.0 / float(w)
            send_frame = cv2.resize(frame, (640, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)

        ok, buf = cv2.imencode(".jpg", send_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ok:
            raise RuntimeError("No se pudo codificar el frame a JPEG.")

        b64_img = base64.b64encode(buf.tobytes()).decode("utf-8")
        result = self._client.run_workflow(
            workspace_name=self.workspace_name,
            workflow_id=self.workflow_id,
            images={"image": f"data:image/jpeg;base64,{b64_img}"},
            use_cache=False,
        )

        raw_result = result[0] if isinstance(result, list) and result else result
        preds = self._extract_predictions(raw_result)

        raw_summary = [
            (str(p.get("class", "")), round(float(p.get("confidence", 0.0)), 3))
            for p in preds
        ]
        logger.info("[ROBOFLOW RAW] preds=%s (umbral=%.2f)", raw_summary, self.confidence_threshold)

        best_label = "vacio"
        best_conf = 0.0

        for p in preds:
            lbl = _norm_label(str(p.get("class", "")))
            conf = float(p.get("confidence", 0.0))
            if lbl in self.labels_map and conf >= self.confidence_threshold and conf > best_conf:
                best_label = lbl
                best_conf = conf

        return best_label, best_conf

    def predict(self, frame: Any) -> DetectionResult:
        if self.mock_mode:
            label = random.choice(list(self.labels_map.keys()))
            conf = round(random.uniform(0.78, 0.99), 3)
            code = self.labels_map[label]
            res = DetectionResult(label=label, code=code, confidence=conf, is_mock=True)
            logger.info("[MOCK] Inspeccion -> %s (codigo=%d, conf=%.2f)", res.label, res.code, res.confidence)
            return res

        label, conf = self._infer_workflow(frame)
        code = self.labels_map.get(label, 0)
        res = DetectionResult(label=label, code=code, confidence=conf, is_mock=False)
        logger.info("Inspeccion -> %s (codigo=%d, conf=%.2f)", res.label, res.code, res.confidence)
        return res

    def inspect(self) -> DetectionResult:
        if self.mock_mode:
            return self.predict(None)
        frame = self.capture_frame()
        return self.predict(frame)
