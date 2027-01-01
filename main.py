"""
TubeGrab API — frontend ke liye backend.
Endpoints:
  GET  /health
  POST /api/info      {"url": "https://..."}  -> title, thumbnail, qualities JSON
  GET  /api/download?url=...&format_id=1080&type=video
  GET  /api/download?url=...&format_id=mp3-320&type=audio

Sirf wahi media download karein jo aap ka apna ho ya jis ki permission/licence ho.
Login/private/DRM content ke liye ye API nahi hai.
"""
import ipaddress
import os
import re
import shutil
import tempfile
import time
from collections import defaultdict, deque
from urllib.parse import urlparse

import yt_dlp
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="TubeGrab API", version="1.0.0")

# Production mein ALLOWED_ORIGINS mein sirf apni website ka domain rakhein,
# maslan: https://www.yourdomain.com
origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

MAX_DURATION = int(os.getenv("MAX_DURATION_SECONDS", "7200"))       # 2 ghante
MAX_FILESIZE = int(os.getenv("MAX_FILESIZE_MB", "2048")) * 1024 * 1024
HEIGHT_LABELS = {
    2160: "4K UHD • 2160p",
    1440: "2K QHD • 1440p",
    1080: "1080p Full HD",
    720: "720p HD",
    480: "480p SD",
    360: "360p SD",
}

# Simple per-IP rate limit (single server ke liye kaafi hai)
_hits = defaultdict(deque)


def rate_limit(request: Request, bucket: str, limit: int, window: int = 60):
    ip = request.client.host if request.client else "unknown"
    key = f"{bucket}:{ip}"
    now = time.time()
    q = _hits[key]
    while q and q[0] < now - window:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(429, "Bohat zyada requests — thodi der baad dobara try karein.")
    q.append(now)


def validate_url(url: str) -> str:
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(400, "Sahi http/https link paste karein.")
    host = parsed.hostname.lower()
    if host in ("localhost",) or host.endswith(".local"):
        raise HTTPException(400, "Ye link allowed nahi hai.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise HTTPException(400, "Ye link allowed nahi hai.")
    except ValueError:
        pass  # hostname hai, IP nahi — theek hai
    return url


def ydl_opts(**extra):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 2,
        "max_filesize": MAX_FILESIZE,
    }
    opts.update(extra)
    return opts


class InfoRequest(BaseModel):
    url: str


@app.get("/")
@app.get("/health")
def health():
    return {"ok": True, "service": "TubeGrab API"}


@app.post("/api/info")
def info(body: InfoRequest, request: Request):
    rate_limit(request, "info", 20)
    url = validate_url(body.url)
    try:
        with yt_dlp.YoutubeDL(ydl_opts(skip_download=True)) as ydl:
            data = ydl.extract_info(url, download=False)
    except Exception:
        raise HTTPException(422, "Video detect nahi hua. Link check karein ya ye video public/available nahi hai.")

    if data.get("is_live"):
        raise HTTPException(422, "Live stream download supported nahi hai.")
    duration = data.get("duration") or 0
    if duration and duration > MAX_DURATION:
        raise HTTPException(422, "Video bohat lambi hai (max 2 ghante).")

    best_by_height = {}
    has_audio = False
    for f in data.get("formats") or []:
        if f.get("acodec") not in (None, "none"):
            has_audio = True
        height = f.get("height")
        if not height or f.get("vcodec") in (None, "none"):
            continue
        # Sirf standard qualities, har height ki sab se achi (badi bitrate wali) format
        if height not in HEIGHT_LABELS:
            continue
        score = f.get("tbr") or f.get("filesize") or f.get("filesize_approx") or 0
        old = best_by_height.get(height)
        if old is None or score > old[0]:
            best_by_height[height] = (score, f)

    formats = []
    for height in sorted(best_by_height, reverse=True):
        f = best_by_height[height][1]
        formats.append({
            "height": height,
            "label": HEIGHT_LABELS[height],
            "ext": "mp4",
            "filesize": f.get("filesize") or f.get("filesize_approx"),
            "format_id": str(height),
        })

    audio = []
    if has_audio:
        audio = [
            {"label": "MP3 Audio • 320kbps (High Quality)", "format_id": "mp3-320", "button": "Download MP3 ♪"},
            {"label": "MP3 Audio • 192kbps (Standard)", "format_id": "mp3-192", "button": "Download MP3 ♪"},
            {"label": "M4A Audio • 128kbps", "format_id": "m4a-128", "button": "Download Audio ♪"},
        ]

    return {
        "title": data.get("title"),
        "thumbnail": data.get("thumbnail"),
        "duration": duration,
        "uploader": data.get("uploader") or data.get("channel"),
        "views": data.get("view_count"),
        "formats": formats,
        "audio": audio,
    }


def safe_filename(title: str, ext: str) -> str:
    name = re.sub(r"[^\w\- ]+", "", title or "tubegrab-download", flags=re.UNICODE).strip()
    return f"{(name or 'tubegrab-download')[:80]}.{ext}"


@app.get("/api/download")
def download(
    request: Request,
    background: BackgroundTasks,
    url: str = Query(...),
    format_id: str = Query(...),
    type: str = Query("video"),
):
    rate_limit(request, "download", 5)
    url = validate_url(url)
    tmpdir = tempfile.mkdtemp(prefix="tubegrab-")
    background.add_task(shutil.rmtree, tmpdir, ignore_errors=True)

    if type == "audio":
        if format_id not in ("mp3-320", "mp3-192", "m4a-128"):
            raise HTTPException(400, "Audio format sahi nahi hai.")
        codec = "mp3" if format_id.startswith("mp3") else "m4a"
        quality = format_id.split("-")[1]
        opts = ydl_opts(
            format="bestaudio/best",
            outtmpl=os.path.join(tmpdir, "%(title).80s.%(ext)s"),
            postprocessors=[{
                "key": "FFmpegExtractAudio",
                "preferredcodec": codec,
                "preferredquality": quality,
            }],
        )
        ext = codec
    else:
        if not format_id.isdigit() or int(format_id) not in HEIGHT_LABELS:
            raise HTTPException(400, "Video quality sahi nahi hai.")
        height = int(format_id)
        opts = ydl_opts(
            # 1080p+ par aksar video-only + audio-only alag hote hain;
            # FFmpeg inhe ek MP4 mein merge kar deta hai.
            format=f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<={height}]+bestaudio/best[height<={height}]",
            merge_output_format="mp4",
            outtmpl=os.path.join(tmpdir, "%(title).80s.%(ext)s"),
        )
        ext = "mp4"

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            data = ydl.extract_info(url, download=True)
    except Exception:
        raise HTTPException(422, "Download prepare nahi hua. Dobara try karein ya chhoti quality choose karein.")

    files = [os.path.join(tmpdir, f) for f in os.listdir(tmpdir)
             if os.path.isfile(os.path.join(tmpdir, f)) and not f.endswith((".part", ".ytdl"))]
    if not files:
        raise HTTPException(422, "File nahi bani. Dobara try karein.")
    path = max(files, key=os.path.getsize)
    if os.path.getsize(path) > MAX_FILESIZE:
        raise HTTPException(413, "File bohat badi hai.")

    return FileResponse(
        path,
        media_type="audio/mpeg" if ext == "mp3" else ("audio/mp4" if ext == "m4a" else "video/mp4"),
        filename=safe_filename(data.get("title"), ext),
    )
