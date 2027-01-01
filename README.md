# TubeGrab API — Free Backend

Ye wohi API hai jo TubeGrab frontend ko chahiye:

- `POST /api/info` — link se title, thumbnail, duration, uploader, views aur
  sirf asal available qualities (4K/2K/1080p/720p/480p/360p) + MP3/M4A options JSON mein
- `GET /api/download?url=...&format_id=1080&type=video` — selected quality ki MP4
  (1080p+ par video + audio FFmpeg se merge)
- `GET /api/download?url=...&format_id=mp3-320&type=audio` — MP3/M4A file
- `GET /health` — server zinda hai ya nahi

Sirf apna ya permission/licence wala media download karein. Login, private ya
DRM content ke liye ye API nahi hai.

## Free deploy — Render (sab se asaan test)

1. GitHub par ek naya repository banao, maslan `tubegrab-api`.
2. Is folder ki saari files (`main.py`, `requirements.txt`, `Dockerfile`,
   `render.yaml`, `README.md`) us repo mein upload kar do.
3. render.com par free account banao → **New → Web Service** → apna
   `tubegrab-api` repo connect karo.
4. Render `render.yaml` khud parh lega (Docker + Free plan). **Deploy** dabao.
5. Deploy ke baad jo address mile, maslan
   `https://tubegrab-api.onrender.com`, wahi frontend code mein
   `API_URL` ki jagah likhna hai.
6. Test: browser mein `https://tubegrab-api.onrender.com/health` kholo —
   `{"ok":true,...}` aye to API live hai.

Free Render ki limits: 512 MB RAM, 15 minute khamoshi ke baad server so jata
hai aur pehli request par jaghne mein takreeban 1 minute lag sakta hai.
4K merge free par slow ho sakta hai ya fail bhi — test ke liye theek hai,
zyada users ke liye nahi.

## Behtar free option — Oracle Cloud Always Free

Asal free VPS hai (ARM server, 10 TB/month outbound). Card verification lagti
hai, free capacity milna kabhi mushkil hota hai, aur bilkul idle server Oracle
wapas bhi le sakta hai. Server mil jaye to Docker se yehi code chala kar
Cloudflare ke peeche laga dein — phir frontend Cloudflare Pages/Blogger par
aur API Oracle par, dono free.

## Cloudflare aur GitHub ka role

- **GitHub Pages** sirf static files (HTML/CSS/JS) deta hai — backend code
  wahan run nahi hota. GitHub sirf code rakhne aur Render ko deploy karne ke
  kaam ayega.
- **Cloudflare Workers Free** mein 100,000 requests/day milti hain lekin sirf
  10 ms CPU per request aur 128 MB memory — FFmpeg/yt-dlp jaisa heavy kaam
  wahan nahi chal sakta. Cloudflare frontend hosting, domain, cache aur
  rate-limit/proxy ke liye best hai, asal conversion ke liye nahi.

## Settings (environment variables)

- `ALLOWED_ORIGINS` — production mein sirf apni website, maslan
  `https://www.yourdomain.com` (test mein `*` chalega)
- `MAX_DURATION_SECONDS` — default 7200 (2 ghante)
- `MAX_FILESIZE_MB` — default 2048

## Apne computer par test

```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

FFmpeg computer par installed hona chahiye. Phir frontend mein
`API_URL = "http://localhost:8000"` likh kar test karein.
