import argparse
import ctypes
import datetime
import json
import os
import re
import shlex
import sys
import threading
import time
import zlib
import frida
import hpack

if os.name == "nt":
    import msvcrt

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CAPTURES_DIR = os.path.join(BASE_DIR, "captures")
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")

RESET = "\033[0m"
DIM = "\033[2m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
MAGENTA = "\033[95m"
WHITE = "\033[97m"

JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+")
SECRET_HDR_RE = re.compile(r"^(authorization|x-api-key|x-token|x-auth-token|cookie|set-cookie)$", re.IGNORECASE)


def enable_ansi() -> None:
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            os.system("")


def build_hook_js(enable_unpin: bool) -> str:
    unpin_flag = "true" if enable_unpin else "false"
    return r"""
'use strict';

const ENABLE_UNPIN = __ENABLE_UNPIN__;
const hookedAddrs = new Set();
const seen = new Set();
let keylogCallbackPtr = null;

function emitInfo(title, body) {
  send({ kind: 'INFO', title: title, body: body });
}

function emitOnce(key, kind, title, body) {
  if (seen.has(key)) return;
  if (seen.size > 4000) seen.clear();
  seen.add(key);
  send({ kind: kind, title: title, body: body });
}

function installNetHooks() {
  try {
    const cp = Module.findExportByName('libc.so', 'connect') || Module.findExportByName(null, 'connect');
    if (cp && !hookedAddrs.has('connect')) {
      hookedAddrs.add('connect');
      Interceptor.attach(cp, {
        onEnter: function (args) {
          try {
            const sa = args[1];
            if (!sa || sa.isNull()) return;
            const family = sa.readU16();
            if (family === 2) {
              const port = (sa.add(2).readU8() << 8) | sa.add(3).readU8();
              if (port === 0) return;
              const ip = [0, 1, 2, 3].map(i => sa.add(4 + i).readU8()).join('.');
              emitOnce('conn:' + ip + ':' + port, 'CONNECT', 'IPv4', ip + ':' + port);
            } else if (family === 10) {
              const port = (sa.add(2).readU8() << 8) | sa.add(3).readU8();
              if (port === 0) return;
              const bytes = new Uint8Array(sa.add(8).readByteArray(16));
              const isV4 = bytes[0]===0 && bytes[1]===0 && bytes[2]===0 && bytes[3]===0 &&
                           bytes[4]===0 && bytes[5]===0 && bytes[6]===0 && bytes[7]===0 &&
                           bytes[8]===0 && bytes[9]===0 && bytes[10]===0xff && bytes[11]===0xff;
              if (isV4) {
                const ip = bytes[12] + '.' + bytes[13] + '.' + bytes[14] + '.' + bytes[15];
                emitOnce('conn:' + ip + ':' + port, 'CONNECT', 'IPv6->4', ip + ':' + port);
              }
            }
          } catch (e) {}
        }
      });
    }
  } catch (e) {}

  try {
    const gai = Module.findExportByName('libc.so', 'getaddrinfo') || Module.findExportByName(null, 'getaddrinfo');
    if (gai && !hookedAddrs.has('getaddrinfo')) {
      hookedAddrs.add('getaddrinfo');
      Interceptor.attach(gai, {
        onEnter: function (args) {
          try {
            if (args[0] && !args[0].isNull()) {
              const host = args[0].readUtf8String();
              if (host) emitOnce('dns:' + host, 'DNS', 'RESOLVE', host);
            }
          } catch (e) {}
        }
      });
    }
  } catch (e) {}
}

function attachKeylogAndVerify(modName) {
  try {
    const setKeylog = Module.findExportByName(modName, 'SSL_CTX_set_keylog_callback');
    const ctxNew = Module.findExportByName(modName, 'SSL_CTX_new');
    if (setKeylog && ctxNew && !hookedAddrs.has('keylog:' + modName)) {
      hookedAddrs.add('keylog:' + modName);
      if (!keylogCallbackPtr) {
        keylogCallbackPtr = new NativeCallback(function (ssl, linePtr) {
          try {
            if (linePtr && !linePtr.isNull()) {
              const line = linePtr.readCString();
              if (line) send({ kind: 'KEYLOG', title: 'SSLKEYLOG', body: line });
            }
          } catch (e) {}
        }, 'void', ['pointer', 'pointer']);
      }
      const fnSetKeylog = new NativeFunction(setKeylog, 'void', ['pointer', 'pointer']);
      Interceptor.attach(ctxNew, {
        onLeave: function (ctx) {
          try {
            if (ctx && !ctx.isNull()) fnSetKeylog(ctx, keylogCallbackPtr);
          } catch (e) {}
        }
      });
      emitInfo('HOOK', 'SSLKEYLOG activo en ' + modName);
    }
  } catch (e) {}

  if (!ENABLE_UNPIN) return;
  ['SSL_CTX_set_verify', 'SSL_set_verify'].forEach(function (sym) {
    try {
      const addr = Module.findExportByName(modName, sym);
      if (!addr || hookedAddrs.has(sym + ':' + addr)) return;
      hookedAddrs.add(sym + ':' + addr);
      Interceptor.attach(addr, {
        onEnter: function (args) {
          args[1] = ptr(0); // SSL_VERIFY_NONE
          args[2] = ptr(0);
        }
      });
      emitInfo('UNPIN', sym + ' neutralizado en ' + modName);
    } catch (e) {}
  });
}

function attachSslSymbol(modName, symName, writeSide) {
  let addr = null;
  try {
    addr = modName ? Module.findExportByName(modName, symName) : Module.findExportByName(null, symName);
  } catch (e) {}
  if (!addr) return false;

  const addrKey = symName + ':' + addr.toString();
  if (hookedAddrs.has(addrKey)) return true;
  hookedAddrs.add(addrKey);

  const owner = Process.findModuleByAddress(addr);
  const ownerName = owner ? owner.name : (modName || 'unknown');

  Interceptor.attach(addr, {
    onEnter: function (args) {
      if (writeSide) {
        try {
          const n = args[2].toInt32();
          if (n > 0 && args[1] && !args[1].isNull()) {
            const raw = args[1].readByteArray(Math.min(n, 262144));
            if (raw) send({ kind: 'TLS_RAW', dir: 'REQ', mod: ownerName, ssl: args[0].toString() }, raw);
          }
        } catch (e) {}
      } else {
        this.ssl = args[0].toString();
        this.buf = args[1];
        this.isEx = (symName === 'SSL_read_ex');
        this.outLenPtr = this.isEx ? args[3] : null;
      }
    },
    onLeave: function (ret) {
      if (writeSide || !this.buf || this.buf.isNull()) return;
      try {
        let n = 0;
        if (this.isEx) {
          if (ret.toInt32() === 1 && this.outLenPtr && !this.outLenPtr.isNull()) n = this.outLenPtr.readUInt();
        } else {
          n = ret.toInt32();
        }
        if (n > 0) {
          const raw = this.buf.readByteArray(Math.min(n, 262144));
          if (raw) send({ kind: 'TLS_RAW', dir: 'RESP', mod: ownerName, ssl: this.ssl }, raw);
        }
      } catch (e) {}
    }
  });
  emitInfo('HOOK', symName + ' en ' + ownerName);
  return true;
}

function scanTls() {
  const mods = Process.enumerateModules();
  for (let i = 0; i < mods.length; i++) {
    const m = mods[i];
    const lname = m.name.toLowerCase();
    const lpath = m.path.toLowerCase();
    if (Process.arch === 'x64' && (lpath.indexOf('arm64') !== -1 || lpath.indexOf('armeabi') !== -1)) {
      continue;
    }
    if (
      lname.indexOf('ssl') !== -1 ||
      lname.indexOf('conscrypt') !== -1 ||
      lname.indexOf('cronet') !== -1 ||
      lname.indexOf('monochrome') !== -1 ||
      lname.indexOf('webview') !== -1 ||
      lname.indexOf('curl') !== -1
    ) {
      attachSslSymbol(m.name, 'SSL_write', true);
      attachSslSymbol(m.name, 'SSL_write_ex', true);
      attachSslSymbol(m.name, 'SSL_read', false);
      attachSslSymbol(m.name, 'SSL_read_ex', false);
      attachKeylogAndVerify(m.name);
    }
  }
}

function installJavaHooks() {
  if (!Java.available) return;
  Java.perform(function () {
    // 1. OkHttp3 RealCall (REQ + RESP)
    ['okhttp3.RealCall', 'okhttp3.internal.connection.RealCall'].forEach(function (clsName) {
      try {
        const RealCall = Java.use(clsName);
        if (RealCall.execute) {
          RealCall.execute.implementation = function () {
            const resp = this.execute();
            try {
              const req = this.request();
              let respBody = '';
              try { respBody = resp.peekBody(65536).string(); } catch (e2) {}
              send({
                kind: 'JAVA_HTTP',
                title: 'OkHttp3',
                body: req.method() + ' ' + req.url().toString() + '\n' + req.headers().toString() +
                      '\n--- RESP ' + resp.code() + ' ---\n' + respBody
              });
            } catch (e) {}
            return resp;
          };
        }
        if (RealCall.enqueue) {
          RealCall.enqueue.implementation = function (cb) {
            try {
              const req = this.request();
              send({
                kind: 'JAVA_HTTP',
                title: 'OkHttp3.enqueue',
                body: req.method() + ' ' + req.url().toString() + '\n' + req.headers().toString()
              });
            } catch (e) {}
            return this.enqueue(cb);
          };
        }
        emitInfo('HOOK', clsName + ' listo');
      } catch (e) {}
    });

    // 2. HttpURLConnection
    try {
      const HUC = Java.use('com.android.okhttp.internal.huc.HttpURLConnectionImpl');
      HUC.getInputStream.implementation = function () {
        const inp = this.getInputStream();
        try {
          send({
            kind: 'JAVA_HTTP',
            title: 'HttpURLConnection',
            body: this.getRequestMethod() + ' ' + this.getURL().toString() + ' -> ' + this.getResponseCode()
          });
        } catch (e) {}
        return inp;
      };
      emitInfo('HOOK', 'HttpURLConnectionImpl listo');
    } catch (e) {}

    // 3. WebView URLs
    try {
      const WebView = Java.use('android.webkit.WebView');
      WebView.loadUrl.overload('java.lang.String').implementation = function (url) {
        send({ kind: 'JAVA_HTTP', title: 'WebView.loadUrl', body: String(url) });
        return this.loadUrl(url);
      };
      WebView.loadUrl.overload('java.lang.String', 'java.util.Map').implementation = function (url, hdrs) {
        send({ kind: 'JAVA_HTTP', title: 'WebView.loadUrl', body: String(url) + '\nHeaders: ' + String(hdrs) });
        return this.loadUrl(url, hdrs);
      };
      emitInfo('HOOK', 'WebView.loadUrl listo');
    } catch (e) {}

    // 4. SSL Unpinning Java (opcional con --unpin)
    if (ENABLE_UNPIN) {
      try {
        const TrustManagerImpl = Java.use('com.android.org.conscrypt.TrustManagerImpl');
        TrustManagerImpl.verifyChain.implementation = function (untrustedChain) {
          return untrustedChain;
        };
        emitInfo('UNPIN', 'Conscrypt TrustManagerImpl.verifyChain');
      } catch (e) {}

      try {
        const Pinner = Java.use('okhttp3.CertificatePinner');
        Pinner.check.overload('java.lang.String', 'java.util.List').implementation = function () {};
        emitInfo('UNPIN', 'okhttp3.CertificatePinner.check');
      } catch (e) {}

      try {
        const WVC = Java.use('android.webkit.WebViewClient');
        WVC.onReceivedSslError.implementation = function (view, handler, err) {
          handler.proceed();
        };
        emitInfo('UNPIN', 'WebViewClient.onReceivedSslError');
      } catch (e) {}
    }
  });
}

emitInfo('INIT', 'arch=' + Process.arch + ' pid=' + Process.id + ' unpin=' + ENABLE_UNPIN);
installNetHooks();
scanTls();
setInterval(scanTls, 4000);
setTimeout(installJavaHooks, 3000);
""".replace("__ENABLE_UNPIN__", unpin_flag)


def dechunk_http(raw_body: bytes) -> bytes:
    out = bytearray()
    pos = 0
    n = len(raw_body)
    while pos < n:
        line_end = raw_body.find(b"\r\n", pos)
        sep_len = 2
        if line_end == -1:
            line_end = raw_body.find(b"\n", pos)
            sep_len = 1
        if line_end == -1:
            break
        size_line = raw_body[pos:line_end].split(b";", 1)[0].strip()
        if not size_line:
            pos = line_end + sep_len
            continue
        try:
            chunk_size = int(size_line, 16)
        except ValueError:
            return raw_body
        pos = line_end + sep_len
        if chunk_size == 0:
            break
        out.extend(raw_body[pos:pos + chunk_size])
        pos += chunk_size
        if raw_body[pos:pos + 2] == b"\r\n":
            pos += 2
        elif raw_body[pos:pos + 1] == b"\n":
            pos += 1
    return bytes(out)


def decompress_body(body: bytes, encoding_header: str) -> bytes:
    enc = encoding_header.lower()
    if not body:
        return b""
    if "gzip" in enc or body[:2] == b"\x1f\x8b":
        try:
            return zlib.decompress(body, 16 + zlib.MAX_WBITS)
        except Exception:
            pass
    if "deflate" in enc:
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                return zlib.decompress(body, wbits)
            except Exception:
                pass
    return body


def format_plain_body(body_bytes: bytes, content_type: str) -> str:
    if not body_bytes:
        return ""
    try:
        text = body_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = body_bytes.decode("latin-1", errors="replace")
    stripped = text.strip()
    if ("json" in content_type.lower() or stripped.startswith("{") or stripped.startswith("[")) and stripped:
        try:
            return json.dumps(json.loads(stripped), indent=2, ensure_ascii=False)
        except Exception:
            pass
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
    return "".join(ch if (ch in "\n\t" or ord(ch) >= 32) else "." for ch in cleaned)


def parse_http1(raw_bytes: bytes):
    sep = raw_bytes.find(b"\r\n\r\n")
    sep_len = 4
    if sep == -1:
        sep = raw_bytes.find(b"\n\n")
        sep_len = 2
    if sep == -1:
        text = raw_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
        first = text.splitlines()[0] if text else ""
        return first, {}, "", text

    head_bytes = raw_bytes[:sep]
    body_bytes = raw_bytes[sep + sep_len:]
    head_text = head_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
    lines = head_text.splitlines()
    first_line = lines[0] if lines else ""

    headers = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            headers[k.strip().lower()] = v.strip()

    if "chunked" in headers.get("transfer-encoding", "").lower():
        body_bytes = dechunk_http(body_bytes)
    body_bytes = decompress_body(body_bytes, headers.get("content-encoding", ""))
    body_text = format_plain_body(body_bytes, headers.get("content-type", ""))
    full_text = f"{head_text}\n\n{body_text}" if body_text else head_text
    return first_line, headers, body_text, full_text


def is_http_complete(buf: bytes) -> bool:
    sep = buf.find(b"\r\n\r\n")
    sep_len = 4
    if sep == -1:
        sep = buf.find(b"\n\n")
        sep_len = 2
    if sep == -1:
        return False
    head = buf[:sep].decode("latin-1", errors="ignore").lower()
    body = buf[sep + sep_len:]
    for line in head.splitlines():
        if line.startswith("content-length:"):
            try:
                return len(body) >= int(line.split(":", 1)[1].strip())
            except ValueError:
                pass
    if "transfer-encoding: chunked" in head:
        return body.endswith(b"0\r\n\r\n") or body.endswith(b"0\n\n")
    if head.startswith(("get ", "head ", "delete ", "options ")):
        return True
    return False


def attach_target(device, pkg: str, do_spawn: bool):
    if do_spawn:
        print(f"  {CYAN}[*]{RESET} Spawneando {WHITE}{pkg}{RESET}...")
        pid = device.spawn([pkg])
        return device.attach(pid), pid

    print(f"  {CYAN}[*]{RESET} Esperando proceso activo de {WHITE}{pkg}{RESET} (ESC para cancelar)...")
    while True:
        if os.name == "nt" and msvcrt.kbhit() and msvcrt.getch() == b"\x1b":
            return None, None
        try:
            apps = {a.identifier: a for a in device.enumerate_applications(scope="minimal")}
            target_pid = apps[pkg].pid if pkg in apps and apps[pkg].pid else None
            if target_pid:
                return device.attach(target_pid), None
            for proc in device.enumerate_processes():
                if proc.name == pkg:
                    return device.attach(proc.pid), None
        except Exception:
            pass
        time.sleep(0.4)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="LZLDROID — Captura TLS + Keys + Unpinning vía Frida Server")
    p.add_argument("--host", default="192.168.100.31:27042", help="IP:puerto de frida-server")
    p.add_argument("--pkg", required=True, help="Paquete objetivo")
    p.add_argument("--spawn", action="store_true", help="Spawnear desde cero en lugar de attach")
    p.add_argument("--unpin", action="store_true", help="Activar SSL unpinning (Java + nativo)")
    p.add_argument("--script", default="", help="Script Frida JS dedicado adicional (default: auto scripts/<pkg>.js)")
    p.add_argument("-f", "--filter-host", default="", help="Filtro de host")
    p.add_argument("-n", "--name", default="", help="Nombre base de salida en captures/")
    return p.parse_args()


def main() -> int:
    enable_ansi()
    args = parse_args()
    os.makedirs(CAPTURES_DIR, exist_ok=True)
    base_name = (args.name or args.pkg).replace("/", "_")
    out_file = os.path.join(CAPTURES_DIR, f"{base_name}_frida_burp.txt")
    curl_file = os.path.join(CAPTURES_DIR, f"{base_name}_frida_curl.txt")
    keys_file = os.path.join(CAPTURES_DIR, f"{base_name}_keys.txt")
    keylog_file = os.path.join(CAPTURES_DIR, f"{base_name}_keylog.log")
    filters = [h.strip().lower() for h in args.filter_host.split(",") if h.strip()]

    dm = frida.get_device_manager()
    device = dm.add_remote_device(args.host)
    session, spawned_pid = attach_target(device, args.pkg, args.spawn)
    if session is None:
        return 0

    f = open(out_file, "a", encoding="utf-8", buffering=1)
    cf = open(curl_file, "a", encoding="utf-8", buffering=1)
    kf = open(keys_file, "a", encoding="utf-8", buffering=1)
    klf = open(keylog_file, "a", encoding="utf-8", buffering=1)

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    f.write(f"\n==================== SESIÓN FRIDA {now_str} ({args.pkg}) ====================\n")
    cf.write(f"\n# ==================== SESIÓN FRIDA CURL {now_str} ({args.pkg}) ====================\n")
    kf.write(f"\n# ==================== KEYS/TOKENS {now_str} ({args.pkg}) ====================\n")

    unpin_badge = f"{GREEN}ON{RESET}" if args.unpin else f"{DIM}OFF{RESET}"
    print(f"\n  {DIM}{'─' * 68}{RESET}")
    print(f"  {GREEN}● FRIDA INTERCEPTANDO EN VIVO{RESET}  {DIM}App:{RESET} {WHITE}{args.pkg}{RESET}  {DIM}Unpin:{RESET} {unpin_badge}")
    print(f"  {DIM}  Burp  :{RESET} {WHITE}{out_file}{RESET}")
    print(f"  {DIM}  cURL  :{RESET} {WHITE}{curl_file}{RESET}")
    print(f"  {DIM}  Keys  :{RESET} {WHITE}{keys_file}{RESET}")
    print(f"  {DIM}  Keylog:{RESET} {WHITE}{keylog_file}{RESET}")
    print(f"  {DIM}  Pulsa {YELLOW}ESC{DIM} o {YELLOW}Ctrl+C{DIM} para detener y volver al menú{RESET}")
    print(f"  {DIM}{'─' * 68}{RESET}\n")

    lock = threading.Lock()
    seq = 0
    seen_keys = set()
    streams = {}
    h2_decoders = {}
    h2_active = set()
    h2_meta = {}

    def host_ok(host: str) -> bool:
        if not filters:
            return True
        low = host.lower()
        return any(x in low for x in filters)

    def extract_secrets(source: str, headers_pairs, body_text: str) -> str:
        tags = []
        for k, v in headers_pairs:
            if SECRET_HDR_RE.match(k):
                key_id = f"hdr:{k.lower()}:{v[:40]}"
                if key_id not in seen_keys:
                    seen_keys.add(key_id)
                    kf.write(f"[{source}] {k}: {v}\n")
                    kf.flush()
                if "AUTH" not in tags:
                    tags.append("AUTH")
        if body_text and "eyJ" in body_text:
            for jwt in JWT_RE.findall(body_text):
                j_id = f"jwt:{jwt[:48]}"
                if j_id not in seen_keys:
                    seen_keys.add(j_id)
                    kf.write(f"[{source}] JWT: {jwt}\n")
                    kf.flush()
                if "JWT" not in tags:
                    tags.append("JWT")
        return f" {MAGENTA}[{','.join(tags)}]{RESET}" if tags else ""

    def print_line(idx: int, tag: str, method: str, host: str, path: str, extra: str = "") -> None:
        m_col = CYAN if method in ("POST", "PUT", "PATCH", "DELETE") else DIM
        t_col = GREEN if tag.startswith("2") else (YELLOW if tag.startswith("3") else (RED if tag.startswith(("4", "5")) else DIM))
        p_short = (path[:48] + "…") if len(path) > 49 else path
        print(f"  {DIM}{idx:04d}{RESET}  {t_col}{tag:<4}{RESET}  {m_col}{method:<6}{RESET}  {WHITE}{host}{RESET}{DIM}{p_short}{RESET}{extra}", flush=True)

    def emit_h2_message(key, sid: int, mod: str, ts: str):
        nonlocal seq
        st = h2_meta.pop((key, sid), None)
        if not st:
            return
        _, direction = key
        hdrs = st["headers"]
        body_bytes = bytes(st["data"])
        hdr_dict = {k.lower(): v for k, v in hdrs}
        method = hdr_dict.get(":method", "")
        path = hdr_dict.get(":path", "")
        auth = hdr_dict.get(":authority", hdr_dict.get("host", ""))
        status = hdr_dict.get(":status", "")
        if not host_ok(auth):
            return

        first_line = f"{method} {path} HTTP/2".strip() if (direction == "REQ" or method) else f"HTTP/2 {status}".strip()
        arrow = ">>> REQUEST " if (direction == "REQ" or method) else "<<< RESPONSE"
        hdr_lines = [first_line] + [f"{k}: {v}" for k, v in hdrs if not k.startswith(":")]
        body_bytes = decompress_body(body_bytes, hdr_dict.get("content-encoding", ""))
        body_text = format_plain_body(body_bytes, hdr_dict.get("content-type", ""))
        full_text = "\n".join(hdr_lines) + (f"\n\n{body_text}" if body_text else "")

        seq += 1
        f.write(f"\n{'─' * 80}\n[{seq:04d}] [{ts}] {arrow} ({mod} h2) | {auth}\n{'─' * 80}\n{full_text}\n")
        f.flush()

        extra = extract_secrets(auth or mod, hdrs, body_text)
        if method:
            url = f"https://{auth}{path}" if auth else path
            c_parts = [f"curl -X {shlex.quote(method)} {shlex.quote(url)}"]
            for k, v in hdrs:
                if not k.startswith(":") and k.lower() not in ("content-length", "host"):
                    c_parts.append(f"  -H {shlex.quote(f'{k}: {v}')}")
            if body_text:
                c_parts.append(f"  --data-raw {shlex.quote(body_text)}")
            cf.write(f"\n# [{seq:04d}] [{ts}] {method} {url}\n" + " \\\n".join(c_parts) + "\n")
            cf.flush()
            print_line(seq, "REQ", method, auth, path, extra)
        elif status:
            print_line(seq, status, "H2", auth, "", extra)

    def decode_h2_stream(key, raw: bytes, mod: str, ts: str):
        ssl_ptr, _ = key
        h2_active.add((ssl_ptr, "REQ"))
        h2_active.add((ssl_ptr, "RESP"))
        dec = h2_decoders.setdefault(key, hpack.Decoder())
        pos = 24 if raw.startswith(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n") else 0
        n = len(raw)
        while pos + 9 <= n:
            flen = int.from_bytes(raw[pos:pos + 3], "big")
            ftype = raw[pos + 3]
            flags = raw[pos + 4]
            sid = int.from_bytes(raw[pos + 5:pos + 9], "big") & 0x7FFFFFFF
            if pos + 9 + flen > n:
                streams[key] = {"buf": bytearray(raw[pos:]), "mod": mod, "ts": time.time()}
                break
            pos += 9
            payload = raw[pos:pos + flen]
            pos += flen
            if ftype == 1:
                p = 1 if (flags & 0x08) else 0
                pad = payload[0] if (flags & 0x08) else 0
                if flags & 0x20:
                    p += 5
                hdr_block = payload[p:len(payload) - pad if pad else len(payload)]
                try:
                    hdrs = dec.decode(hdr_block)
                except Exception:
                    hdrs = [("hpack-error", hdr_block[:48].hex())]
                st = h2_meta.setdefault((key, sid), {"headers": [], "data": bytearray()})
                st["headers"].extend(hdrs)
                if flags & 0x01:
                    emit_h2_message(key, sid, mod, ts)
            elif ftype == 0:
                p = 1 if (flags & 0x08) else 0
                pad = payload[0] if (flags & 0x08) else 0
                st = h2_meta.setdefault((key, sid), {"headers": [], "data": bytearray()})
                st["data"].extend(payload[p:len(payload) - pad if pad else len(payload)])
                if flags & 0x01:
                    emit_h2_message(key, sid, mod, ts)
        for (k, sid) in [k2 for k2 in list(h2_meta.keys()) if k2[0] == key]:
            if h2_meta[(k, sid)]["headers"] or h2_meta[(k, sid)]["data"]:
                emit_h2_message(key, sid, mod, ts)

    def flush_stream(key):
        nonlocal seq
        entry = streams.pop(key, None)
        if not entry or not entry["buf"]:
            return
        raw = bytes(entry["buf"])
        _, direction = key
        mod = entry["mod"]
        ts = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]

        if (
            key in h2_active
            or (key[0], "REQ") in h2_active
            or raw.startswith(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n")
            or (len(raw) >= 9 and raw[3] == 4 and raw[5:9] == b"\x00\x00\x00\x00")
        ):
            decode_h2_stream(key, raw, mod, ts)
            return

        head_probe = raw[:64].lstrip()
        if not (head_probe.startswith((b"GET ", b"POST ", b"PUT ", b"DELETE ", b"PATCH ", b"HEAD ", b"OPTIONS ", b"HTTP/")) or b"host:" in raw[:512].lower()):
            return

        first_line, headers, body_text, full_text = parse_http1(raw)
        host = headers.get("host", "")
        if not full_text.strip() or not host_ok(host):
            return

        seq += 1
        arrow = ">>> REQUEST " if direction == "REQ" else "<<< RESPONSE"
        f.write(f"\n{'─' * 80}\n[{seq:04d}] [{ts}] {arrow} ({mod})\n{'─' * 80}\n{full_text}\n")
        f.flush()

        extra = extract_secrets(host or mod, list(headers.items()), body_text)
        parts = first_line.split(" ")
        if direction == "REQ" and len(parts) >= 2:
            method, path = parts[0], parts[1]
            url = f"https://{host}{path}" if host else path
            c_parts = [f"curl -X {shlex.quote(method)} {shlex.quote(url)}"]
            for k, v in headers.items():
                if k not in ("content-length", "host"):
                    c_parts.append(f"  -H {shlex.quote(f'{k}: {v}')}")
            if body_text:
                c_parts.append(f"  --data-raw {shlex.quote(body_text)}")
            cf.write(f"\n# [{seq:04d}] [{ts}] {method} {url}\n" + " \\\n".join(c_parts) + "\n")
            cf.flush()
            print_line(seq, "REQ", method, host, path, extra)
        else:
            code = parts[1] if len(parts) >= 2 else "RESP"
            print_line(seq, code, "HTTP", host, "", extra)

    def flusher_loop():
        while not stop_event.is_set():
            time.sleep(0.2)
            now = time.time()
            with lock:
                for k in [k for k, v in streams.items() if now - v["ts"] >= 0.35]:
                    flush_stream(k)

    stop_event = threading.Event()
    threading.Thread(target=flusher_loop, daemon=True).start()

    def on_message(message, data):
        ts = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        if message.get("type") != "send":
            return
        p = message.get("payload", {})
        kind = p.get("kind")
        if kind == "TLS_RAW" and data:
            key = (p.get("ssl", "?"), p.get("dir", "REQ"))
            with lock:
                if key not in streams:
                    streams[key] = {"buf": bytearray(), "mod": p.get("mod", ""), "ts": time.time()}
                streams[key]["buf"].extend(data)
                streams[key]["ts"] = time.time()
                if is_http_complete(bytes(streams[key]["buf"])):
                    flush_stream(key)
        elif kind == "KEYLOG":
            with lock:
                klf.write(p.get("body", "") + "\n")
                klf.flush()
        elif kind == "CIPHER":
            with lock:
                body_str = p.get("body", "")
                try:
                    body_fmt = json.dumps(json.loads(body_str), indent=2, ensure_ascii=False)
                except Exception:
                    body_fmt = body_str
                f.write(f"\n{'─' * 80}\n[{ts}] [{p.get('title')}] JSON DESCIFRADO\n{'─' * 80}\n{body_fmt}\n")
                f.flush()
                extra = extract_secrets(p.get("title", "CIPHER"), [], body_fmt)
                preview = body_str[:95].replace("\n", " ")
                print(f"  {MAGENTA}PLAIN{RESET} {CYAN}{p.get('title'):<14}{RESET}  {WHITE}{preview}{RESET}{extra}", flush=True)
        elif kind == "JAVA_HTTP":
            with lock:
                f.write(f"\n[{ts}] [JAVA_HTTP] {p.get('title')}: {p.get('body')}\n")
                f.flush()
                extra = extract_secrets(p.get("title", "JAVA"), [], p.get("body", ""))
                first = (p.get("body", "") or "").splitlines()[0][:72]
                print(f"  {DIM}JAVA{RESET}  {CYAN}{p.get('title'):<16}{RESET}  {WHITE}{first}{RESET}{extra}", flush=True)
        elif kind in ("DNS", "CONNECT"):
            with lock:
                f.write(f"[{ts}] [{kind}] {p.get('title')}: {p.get('body')}\n")
                f.flush()
        elif kind == "INFO":
            print(f"  {DIM}[{p.get('title')}] {p.get('body')}{RESET}", flush=True)

    script_src = build_hook_js(args.unpin)
    if args.unpin:
        global_unpin_path = os.path.join(SCRIPTS_DIR, "lzl_sslpinning.js")
        if os.path.exists(global_unpin_path):
            with open(global_unpin_path, "r", encoding="utf-8") as gf:
                script_src = gf.read() + "\n;\n" + script_src
            print(f"  {CYAN}[UNPIN]{RESET} Global cargado: {WHITE}scripts/lzl_sslpinning.js{RESET}")

    custom_path = args.script.strip() or os.path.join(SCRIPTS_DIR, f"{args.pkg}.js")
    if os.path.exists(custom_path):
        with open(custom_path, "r", encoding="utf-8") as sf:
            custom_js = sf.read()
        script_src = custom_js + "\n;\n" + script_src
        print(f"  {CYAN}[SCRIPT]{RESET} Cargado dedicado: {WHITE}{custom_path}{RESET}")

    script = session.create_script(script_src)
    script.on("message", on_message)
    script.load()
    if spawned_pid is not None:
        device.resume(spawned_pid)

    try:
        while not session.is_detached:
            if os.name == "nt" and msvcrt.kbhit() and msvcrt.getch() == b"\x1b":
                print(f"\n  {YELLOW}[ESC] Deteniendo captura Frida...{RESET}")
                break
            time.sleep(0.1)
    except KeyboardInterrupt:
        print(f"\n  {YELLOW}[*] Deteniendo captura Frida...{RESET}")
    finally:
        stop_event.set()
        with lock:
            for k in list(streams.keys()):
                flush_stream(k)
        try:
            session.detach()
        except Exception:
            pass
        for fh in (f, cf, kf, klf):
            fh.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
