#!/usr/bin/env python3
"""
Simple multi-user file sharing server (shares the script's own folder).

- Serves ONLY the directory this file lives in by default
- Clean file list page
- One-click downloads (Content-Disposition: attachment)
- Streams large files efficiently
- Optional auth via Bearer token or ?token=
- Directory traversal protection
- CORS enabled
- Healthcheck: /healthz

Run:
  python3 -m pip install fastapi uvicorn[standard] python-multipart
  python3 share_server.py
Then visit: http://<this-machine-ip>:8000
"""

import argparse
import mimetypes
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Request, Header
from fastapi.responses import HTMLResponse, FileResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware

# -------- Config (defaults to the script's own folder) --------
SCRIPT_DIR = Path(__file__).resolve().parent

def parse_args():
    p = argparse.ArgumentParser(description="Simple File Share")
    p.add_argument(
        "--share-dir",
        default=str(SCRIPT_DIR),
        help="Directory to share (default: the folder this script is in)",
    )
    p.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    p.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000)")
    p.add_argument("--share-token", default=None, help="Optional bearer token for auth")
    return p.parse_args()

_args = parse_args()
SHARE_DIR: Path = Path(_args.share_dir).resolve()
HOST: str = _args.host
PORT: int = _args.port
SHARE_TOKEN: Optional[str] = _args.share_token

app = FastAPI(title="Simple File Share", version="1.2.0")

# CORS: allow all (tighten if needed)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=False,
)

# -------- Helpers --------
def _require_token(authorization: Optional[str], request: Optional[Request] = None):
    """
    If SHARE_TOKEN is set, accept either:
      - Authorization: Bearer <token>
      - ?token=<token> (convenient for browsers)
    """
    if not SHARE_TOKEN:
        return
    supplied = None
    if authorization and authorization.startswith("Bearer "):
        supplied = authorization.split(" ", 1)[1].strip()
    elif request is not None:
        supplied = request.query_params.get("token")
    if supplied != SHARE_TOKEN:
        if supplied is None:
            raise HTTPException(status_code=401, detail="Missing bearer token (or ?token=)")
        raise HTTPException(status_code=403, detail="Invalid token")

def _safe_path(rel: str) -> Path:
    # Normalize and ensure the target is inside SHARE_DIR
    target = (SHARE_DIR / rel).resolve()
    try:
        # Prefer robust relative_to check (works on all 3.8+)
        target.relative_to(SHARE_DIR)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid path")
    return target

def _list_files(base: Path) -> List[Path]:
    # one-level listing; adjust to rglob('*') if you want recursive
    return sorted([p for p in base.iterdir() if p.is_file()])

# -------- Routes --------
@app.get("/healthz", response_class=PlainTextResponse)
async def healthz():
    return "ok"

@app.get("/", response_class=HTMLResponse)
async def index(request: Request, authorization: Optional[str] = Header(None)):
    _require_token(authorization, request)
    if not SHARE_DIR.exists():
        raise HTTPException(status_code=500, detail=f"SHARE_DIR not found: {SHARE_DIR}")

    files = _list_files(SHARE_DIR)
    head = """
    <html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>File Share</title>
    <style>
      body{font-family:system-ui,Segoe UI,Roboto,Helvetica,Arial,sans-serif;max-width:900px;margin:40px auto;padding:0 16px}
      h1{font-size:1.4rem;margin:0 0 8px}
      .note{color:#555;margin:0 0 20px}
      table{width:100%;border-collapse:collapse}
      th,td{text-align:left;padding:10px;border-bottom:1px solid #eee;font-size:0.95rem}
      a{color:#0366d6;text-decoration:none}
      a:hover{text-decoration:underline}
      code{background:#f6f8fa;padding:2px 6px;border-radius:6px}
    </style></head><body>
    """
    auth_note = (
        "<p class='note'>Auth enabled. Use header <code>Authorization: Bearer &lt;token&gt;</code> "
        "or append <code>?token=&lt;token&gt;</code>.</p>"
        if SHARE_TOKEN else "<p class='note'>Auth disabled.</p>"
    )
    rows = "\n".join(
        f"<tr><td>{p.name}</td>"
        f"<td>{(p.stat().st_size/1024/1024):.2f} MB</td>"
        f"<td><a href='/download/{p.name}'>Download</a></td></tr>"
        for p in files
    ) or "<tr><td colspan='3'><em>No files in share directory.</em></td></tr>"

    html = f"""
    {head}
    <h1>File Share</h1>
    <p class="note">Serving from <code>{SHARE_DIR}</code></p>
    {auth_note}
    <table>
      <thead><tr><th>Name</th><th>Size</th><th>Action</th></tr></thead>
      <tbody>
        {rows}
      </tbody>
    </table>
    </body></html>
    """
    return HTMLResponse(content=html, status_code=200)

@app.get("/download/{filename}")
async def download(filename: str, authorization: Optional[str] = Header(None), request: Request = None):
    _require_token(authorization, request)
    target = _safe_path(filename)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    guessed = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return FileResponse(
        path=str(target),
        media_type=guessed,
        filename=target.name,
        headers={"Accept-Ranges": "bytes"},
    )

if __name__ == "__main__":
    import uvicorn
    print(f"[FileShare] Serving {SHARE_DIR} on http://{HOST}:{PORT} (auth: {'on' if SHARE_TOKEN else 'off'})")
    # Run by passing the app object directly (avoids module-name import quirks)
    uvicorn.run(app, host=HOST, port=PORT, reload=False, access_log=True)

