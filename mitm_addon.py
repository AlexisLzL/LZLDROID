import datetime
import json
import os
import shlex
import threading
from mitmproxy import http  # type: ignore

OUT_FILE = os.environ.get("LZL_OUT_FILE", "capture_burp.txt")
CURL_FILE = os.environ.get("LZL_CURL_FILE", "")
HOST_FILTER = [h.strip().lower() for h in os.environ.get("LZL_FILTER_HOST", "").split(",") if h.strip()]

RESET = "\033[0m"
DIM = "\033[2m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
WHITE = "\033[97m"


class LzlBurpLogger:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.seq = 0
        os.makedirs(os.path.dirname(os.path.abspath(OUT_FILE)), exist_ok=True)
        self.f = open(OUT_FILE, "a", encoding="utf-8", buffering=1)
        self.f.write(
            f"\n==================== SESIÓN MITM {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ====================\n"
        )
        self.f.flush()

        self.cf = None
        if CURL_FILE:
            os.makedirs(os.path.dirname(os.path.abspath(CURL_FILE)), exist_ok=True)
            self.cf = open(CURL_FILE, "a", encoding="utf-8", buffering=1)
            self.cf.write(
                f"\n# ==================== SESIÓN CURL {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ====================\n"
            )
            self.cf.flush()

    def _matches_host(self, host: str) -> bool:
        if not HOST_FILTER:
            return True
        low = host.lower()
        return any(f in low for f in HOST_FILTER)

    def _fmt_body(self, content: bytes, ctype: str) -> str:
        if not content:
            return ""
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = content.decode("latin-1", errors="replace")
        stripped = text.strip()
        if ("json" in ctype.lower() or stripped.startswith("{") or stripped.startswith("[")) and stripped:
            try:
                return json.dumps(json.loads(stripped), indent=2, ensure_ascii=False)
            except Exception:
                pass
        return text.replace("\r\n", "\n").rstrip("\n")

    def _to_curl(self, req: http.Request) -> str:
        parts = [f"curl -X {shlex.quote(req.method)} {shlex.quote(req.pretty_url)}"]
        for k, v in req.headers.items():
            if k.lower() in ("content-length", "host"):
                continue
            parts.append(f"  -H {shlex.quote(f'{k}: {v}')}")
        raw_body = req.get_content(strict=False)
        if raw_body:
            try:
                body_str = raw_body.decode("utf-8")
                parts.append(f"  --data-raw {shlex.quote(body_str)}")
            except UnicodeDecodeError:
                pass
        return " \\\n".join(parts)

    def response(self, flow: http.HTTPFlow) -> None:
        req = flow.request
        if not self._matches_host(req.pretty_host):
            return

        ts = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        resp = flow.response

        req_line = f"{req.method} {req.path} {req.http_version}"
        req_hdrs = "\n".join(f"{k}: {v}" for k, v in req.headers.items())
        req_body = self._fmt_body(req.get_content(strict=False) or b"", req.headers.get("content-type", ""))
        req_full = f"{req_line}\n{req_hdrs}" + (f"\n\n{req_body}" if req_body else "")

        resp_line = f"{resp.http_version} {resp.status_code} {resp.reason}"
        resp_hdrs = "\n".join(f"{k}: {v}" for k, v in resp.headers.items())
        resp_body = self._fmt_body(resp.get_content(strict=False) or b"", resp.headers.get("content-type", ""))
        resp_full = f"{resp_line}\n{resp_hdrs}" + (f"\n\n{resp_body}" if resp_body else "")

        with self.lock:
            self.seq += 1
            s = self.seq
            block = (
                f"\n{'─' * 80}\n"
                f"[{s:04d}] [{ts}] >>> REQUEST  | {req.pretty_host}\n"
                f"{'─' * 80}\n{req_full}\n"
                f"\n{'─' * 80}\n"
                f"[{s:04d}] [{ts}] <<< RESPONSE | {resp.status_code} ({req.pretty_host})\n"
                f"{'─' * 80}\n{resp_full}\n"
            )
            self.f.write(block)
            self.f.flush()

            if self.cf is not None:
                self.cf.write(f"\n# [{s:04d}] [{ts}] {req.method} {req.pretty_url} -> {resp.status_code}\n")
                self.cf.write(self._to_curl(req) + "\n")
                self.cf.flush()

            sc = resp.status_code
            sc_col = GREEN if 200 <= sc < 300 else (YELLOW if 300 <= sc < 400 else RED)
            m_col = CYAN if req.method in ("POST", "PUT", "PATCH", "DELETE") else DIM
            path_short = (req.path[:54] + "…") if len(req.path) > 55 else req.path
            print(
                f"  {DIM}{s:04d}{RESET}  {sc_col}{sc:<3}{RESET}  {m_col}{req.method:<6}{RESET}  "
                f"{WHITE}{req.pretty_host}{RESET}{DIM}{path_short}{RESET}",
                flush=True,
            )

    def done(self) -> None:
        for fh in (self.f, self.cf):
            if fh is not None:
                try:
                    fh.close()
                except Exception:
                    pass


addons = [LzlBurpLogger()]
