"""Fotos, gravação de vídeo (FFmpeg com aceleração Intel QSV) e câmara virtual."""
from __future__ import annotations

import datetime as dt
import glob
import os
import queue
import re
import shutil
import subprocess
import threading
from pathlib import Path

import cv2
import numpy as np

NO_WINDOW = 0x08000000


def find_ffmpeg() -> str | None:
    import sys
    if getattr(sys, "frozen", False):   # versão instalada: FFmpeg incluído
        bundled = Path(getattr(sys, "_MEIPASS", "")) / "bin" / "ffmpeg.exe"
        if bundled.exists():
            return str(bundled)
    found = shutil.which("ffmpeg")
    if found:
        return found
    pattern = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages", "*FFmpeg*", "**", "ffmpeg.exe")
    hits = glob.glob(pattern, recursive=True)
    return hits[0] if hits else None


def _safe(text: str) -> str:
    return re.sub(r"[^\w\-]+", "-", text.strip(), flags=re.UNICODE).strip("-") or "x"


def output_folder(settings, kind: str, day: dt.date | None = None) -> Path:
    """Pasta onde se grava um ficheiro do tipo «photo» ou «video».

    - Pasta própria escolhida pelo operador (photo_dir / video_dir): <pasta>/<AAAA-MM-DD>/
    - Sem pasta própria: <pasta geral>/<AAAA-MM-DD>/<Fotos|Videos>/
    Com «date_folders» desligado, omite-se a subpasta da data.
    """
    own = (settings.get("photo_dir" if kind == "photo" else "video_dir") or "").strip()
    folder = Path(own) if own else Path(settings["output_dir"])
    if settings.get("date_folders", True):
        folder = folder / (day or dt.date.today()).strftime("%Y-%m-%d")
    if not own:
        folder = folder / ("Fotos" if kind == "photo" else "Videos")
    return folder


def output_path(settings, kind: str, ext: str) -> Path:
    """<pasta>/<AAAA-MM-DD>/<Fotos|Videos>/<projeto>_<cena>_T01_<hhmmss>.<ext>  (ver output_folder)

    Estrutura previsível para importar no Premiere, CapCut, DaVinci ou sincronizar na cloud.
    """
    now = dt.datetime.now()
    folder = output_folder(settings, kind, now.date())
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{_safe(settings['project'])}_{_safe(settings['scene'])}_T{int(settings['take']):02d}_{now.strftime('%H%M%S')}"
    path = folder / f"{name}.{ext}"
    n = 2
    while path.exists():
        path = folder / f"{name}_{n}.{ext}"
        n += 1
    return path


def save_image(img: np.ndarray, path: Path, fmt: str, alpha: np.ndarray | None = None) -> Path:
    """Grava a foto; com `alpha` (chroma transparente) PNG/TIFF ficam com transparência.

    Usa imencode + tofile porque o cv2.imwrite falha em silêncio com acentos no caminho.
    """
    if alpha is not None and fmt in ("png", "tiff"):
        if alpha.shape[:2] != img.shape[:2]:
            alpha = cv2.resize(alpha, (img.shape[1], img.shape[0]))
        img = cv2.merge((*cv2.split(img), alpha))
    if fmt == "png":
        ok, buf = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 3])
    elif fmt == "tiff":
        ok, buf = cv2.imencode(".tiff", img)
    else:
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 100, cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    if not ok:
        raise RuntimeError(f"não foi possível codificar a imagem ({fmt})")
    buf.tofile(str(path))
    return path


def stack_frames(frames: list[np.ndarray]) -> np.ndarray:
    """Empilhamento por média (reduz ruído ~sqrt(N)); para fotos noturnas com câmara parada."""
    acc = np.zeros(frames[0].shape, np.float32)
    for f in frames:
        acc += f
    acc /= len(frames)
    return np.clip(acc + 0.5, 0, 255).astype(np.uint8)


def best_sharpness(frames: list[np.ndarray]) -> np.ndarray:
    """Do burst, escolhe o frame mais nítido (menos tremido/desfocado)."""
    def score(f):
        g = cv2.cvtColor(cv2.resize(f, (640, 360)), cv2.COLOR_BGR2GRAY)
        return cv2.Laplacian(g, cv2.CV_64F).var()
    return max(frames, key=score)


_encoder_cache: dict[str, bool] = {}


def encoder_available(ffmpeg: str, codec: str) -> bool:
    if codec in _encoder_cache:
        return _encoder_cache[codec]
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=640x360:d=0.2",
            "-frames:v", "3", "-c:v", codec, "-f", "null", "-"]
    try:
        ok = subprocess.run(args, capture_output=True, timeout=20, creationflags=NO_WINDOW).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    _encoder_cache[codec] = ok
    return ok


CODECS = {
    "auto": "Automático (H.264, recomendado)",
    "h264_qsv": "H.264 - Intel QSV (poupa CPU)",
    "hevc_qsv": "H.265 - Intel QSV (ficheiros menores)",
    "libx264": "H.264 - CPU (compatível)",
    "mjpeg": "MJPEG intra (edição pesada sem perdas visíveis)",
    "prores4444": "ProRes 4444 com transparência (chroma) - .mov",
    "prores_log": "LOG S-Log3 · ProRes 422 HQ 10 bits (para color grading) - .mov",
}


class Recorder:
    """Recebe frames processados e envia-os ao FFmpeg numa thread própria."""

    def __init__(self, ffmpeg: str, path: Path, size: tuple[int, int], fps: float, codec: str, quality: int, audio_device: str = "") -> None:
        self.path = path
        self.size = size
        self._q: queue.Queue = queue.Queue(maxsize=24)
        self.dropped = 0
        self.frames = 0
        if codec == "auto":
            # x264 "veryfast" mantém 30 fps sem perdas; o QSV deste iGPU perde ~6% a 1080p30
            codec = "libx264" if encoder_available(ffmpeg, "libx264") else "h264_qsv"
        self.codec = codec
        w, h = size
        self.wants_alpha = codec == "prores4444"   # a captura envia BGRA (alfa do chroma)
        self.log = codec == "prores_log"           # curva S-Log3 a 10 bits (sem banding)
        self._log_lut = None
        if self.log:
            from .photo_formats import log_table_u16
            self._log_lut = log_table_u16()
        if (self.wants_alpha or self.log) and path.suffix.lower() != ".mov":
            path = path.with_suffix(".mov")
            self.path = path
        # Envia YUV 4:2:0 já convertido (OpenCV SIMD): metade dos bytes e o FFmpeg não converte cor
        self._yuv = codec not in ("mjpeg", "prores4444", "prores_log") and w % 2 == 0 and h % 2 == 0
        pix_in = "yuv420p" if self._yuv else ("bgra" if self.wants_alpha else ("bgr48le" if self.log else "bgr24"))
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
               "-thread_queue_size", "64", "-use_wallclock_as_timestamps", "1",
               "-f", "rawvideo", "-pix_fmt", pix_in, "-s", f"{w}x{h}", "-color_range", "tv", "-i", "-"]
        if audio_device:
            cmd += ["-thread_queue_size", "1024", "-f", "dshow", "-audio_buffer_size", "50", "-i", f"audio={audio_device}"]
        cmd += ["-map", "0:v"] + (["-map", "1:a"] if audio_device else [])
        cmd += ["-fps_mode", "cfr", "-r", str(int(round(fps)) or 30)]
        q = max(1, min(51, int(quality)))
        if codec in ("h264_qsv", "hevc_qsv"):
            cmd += ["-c:v", codec, "-preset", "medium", "-global_quality", str(q), "-pix_fmt", "nv12"]
        elif codec == "mjpeg":
            cmd += ["-c:v", "mjpeg", "-q:v", "2", "-pix_fmt", "yuvj422p"]
        elif codec == "prores_log":
            # encoder "prores" (aw): 39 fps a 1080p neste portátil; o prores_ks só faz ~13 fps
            cmd += ["-c:v", "prores", "-profile:v", "3", "-pix_fmt", "yuv422p10le", "-vendor", "apl0",
                    "-color_primaries", "bt709", "-colorspace", "bt709", "-metadata", "comment=Alflor Studio S-Log3 / Rec709"]
        elif codec == "prores4444":
            cmd += ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
                    "-alpha_bits", "8", "-vendor", "apl0", "-qscale:v", "9"]
        else:
            cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(q), "-pix_fmt", "yuv420p"]
        if audio_device:
            cmd += ["-c:a", "aac", "-b:a", "192k"]
        if path.suffix.lower() == ".mp4":
            cmd += ["-movflags", "+faststart"]
        cmd += [str(path)]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
        self._thread = threading.Thread(target=self._pump, name="recorder", daemon=True)
        self._thread.start()
        self.started = dt.datetime.now()

    def write(self, frame: np.ndarray) -> None:
        if self.wants_alpha and frame.ndim == 3 and frame.shape[2] == 3:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA)
        if (frame.shape[1], frame.shape[0]) != self.size:
            frame = cv2.resize(frame, self.size)
        try:
            self._q.put_nowait(frame)
        except queue.Full:
            self.dropped += 1  # o FFmpeg compensa com carimbo de tempo real

    def _pump(self) -> None:
        assert self.proc.stdin
        while True:
            frame = self._q.get()
            if frame is None:
                break
            try:
                if self._yuv:
                    frame = cv2.cvtColor(frame, cv2.COLOR_BGR2YUV_I420)
                elif self.log:
                    frame = cv2.LUT(frame, self._log_lut)   # 8 bits → S-Log3 16 bits (~7 ms a 1080p)
                self.proc.stdin.write(memoryview(frame).cast("B"))
                self.frames += 1
            except (OSError, ValueError):   # FFmpeg terminou / pipe fechado
                break

    def stop(self) -> str:
        self._q.put(None)
        self._thread.join(15)
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            _, err = self.proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            err = b"timeout"
        return (err or b"").decode("utf-8", "replace").strip()


class VirtualCam:
    """Saída para a câmara virtual do OBS (aparece no Zoom, Teams, Meet, browsers…)."""

    def __init__(self, size: tuple[int, int], fps: float) -> None:
        import pyvirtualcam
        self._cam = pyvirtualcam.Camera(width=size[0], height=size[1], fps=fps or 30,
                                        fmt=pyvirtualcam.PixelFormat.BGR, backend="obs")
        self.device = self._cam.device
        self.size = size

    def write(self, frame: np.ndarray) -> None:
        if (frame.shape[1], frame.shape[0]) != self.size:
            frame = cv2.resize(frame, self.size)
        self._cam.send(frame)

    def close(self) -> None:
        self._cam.close()
