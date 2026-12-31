import argparse
import ctypes
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time

if os.name == "nt":
    import msvcrt

AUTHOR = "Alexis LzL"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE_DIR, ".lzldroid_target")
CAPTURES_DIR = os.path.join(BASE_DIR, "captures")
APKS_DIR = os.path.join(BASE_DIR, "apks")
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
FRIDA_LOCAL_BIN = os.path.join(BASE_DIR, "Frida_Server", "frida-server")
FRIDA_BURP_SCRIPT = os.path.join(BASE_DIR, "frida_burp.py")
MITM_ADDON = os.path.join(BASE_DIR, "mitm_addon.py")

ADB_EXE = os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe")
MITMDUMP_EXE = os.path.join(os.path.dirname(sys.executable), "Scripts", "mitmdump.exe")
if not os.path.exists(MITMDUMP_EXE):
    MITMDUMP_EXE = r"C:\Users\coron\AppData\Local\Programs\Python\Python314\Scripts\mitmdump.exe"

DEFAULT_TARGET = "192.168.100.31:43113"
DEFAULT_MITM_PORT = 8888
DEFAULT_FRIDA_PORT = 27042
DEFAULT_FRIDA_BIN = "/data/local/tmp/frida-server"


def enable_ansi() -> None:
    """Habilita secuencias ANSI en consola Windows."""
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            os.system("")


class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    # Paleta Android Hacking (Neon Android Green -> Emerald -> Cyber Cyan)
    ANDROID = "\033[38;2;61;220;132m"     # #3DDC84 Android official neon green
    MATRIX = "\033[38;2;0;255;135m"       # #00FF87 Matrix bright green
    EMERALD = "\033[38;2;20;184;122m"     # #14B87A Deep emerald
    CYAN = "\033[38;2;0;229;255m"         # #00E5FF Cyber cyan
    BLUE = "\033[38;2;0;176;255m"         # #00B0FF Electric teal-blue
    MAGENTA = "\033[38;2;61;220;132m"     # Prompt accent (Android green)
    GREEN = "\033[38;2;61;220;132m"
    YELLOW = "\033[38;2;255;196;0m"       # #FFC400 Amber
    RED = "\033[38;2;255;82;82m"          # #FF5252 Crimson
    WHITE = "\033[38;2;230;245;238m"      # #E6F5EE Ice mint white
    SLATE = "\033[38;2;96;120;112m"       # #607870 Muted slate border


BANNER_FILE = os.path.join(BASE_DIR, "banner.txt")
LOGO_FILE = os.path.join(BASE_DIR, "banner_compact.txt")

DEFAULT_LOGO_LINES = [
    r"    __ _____   __    ____  ____  ____  ________",
    r"   / //__  /  / /   / __ \/ __ \/ __ \/  _/ __ \ ",
    r"  / /   / /  / /   / / / / /_/ / / / // // / / /",
    r" / /___/ /__/ /___/ /_/ / _, _/ /_/ // // /_/ /",
    r"/_____/____/_____/_____/_/ |_|\____/___/_____/",
]


def load_logo_lines() -> list[str]:
    if os.path.exists(LOGO_FILE):
        try:
            with open(LOGO_FILE, "r", encoding="utf-8") as fh:
                lines = [ln.rstrip("\r\n") for ln in fh if ln.strip()]
            if lines:
                return lines[:6]
        except Exception:
            pass
    return DEFAULT_LOGO_LINES


def load_portrait_lines() -> list[str]:
    if os.path.exists(BANNER_FILE):
        try:
            with open(BANNER_FILE, "r", encoding="utf-8") as fh:
                raw = [ln.rstrip("\r\n") for ln in fh]
            non_empty = [r for r, ln in enumerate(raw) if any(c != "\u2800" and not c.isspace() for c in ln)]
            if non_empty:
                r0, r1 = min(non_empty), max(non_empty)
                c0 = min(i for r in range(r0, r1 + 1) for i, c in enumerate(raw[r]) if c != "\u2800" and not c.isspace())
                c1 = max(i for r in range(r0, r1 + 1) for i, c in enumerate(raw[r]) if c != "\u2800" and not c.isspace())
                return [raw[r][c0:c1 + 1] for r in range(r0, r1 + 1)][:18]
        except Exception:
            pass
    return [
        "      \\   /     ",
        "     .─────.    ",
        "    / •   • \\   ",
        "   │─────────│  ",
        "   │  LZL-OS │  ",
        "    '─┬───┬─'   ",
    ]


def clear_screen() -> None:
    if os.name == "nt":
        os.system("cls")
    sys.stdout.write("\033[3J\033[2J\033[H")
    sys.stdout.flush()


def print_banner(animate: bool = True, right_extra: list[str] | None = None) -> None:
    portrait = load_portrait_lines()
    logo_lines = load_logo_lines()
    logo_palette = [C.MATRIX, C.ANDROID, C.EMERALD, C.CYAN, C.BLUE, C.BLUE]
    w = 62

    right_panel: list[str] = []
    for i, line in enumerate(logo_lines):
        color = logo_palette[min(i, len(logo_palette) - 1)]
        right_panel.append(f" {C.BOLD}{color}{line}{C.RESET}")

    top_b = f"{C.SLATE}╭{'─' * w}╮{C.RESET}"
    bot_b = f"{C.SLATE}╰{'─' * w}╯{C.RESET}"
    row1_txt = "MOBILE LAB SUITE  •  ADB │ KernelSU │ MITM │ Frida │ Unpin"
    row1 = (
        f"{C.SLATE}│{C.RESET}  "
        f"{C.MATRIX}{C.BOLD}MOBILE LAB SUITE{C.RESET}  {C.SLATE}•{C.RESET}  "
        f"{C.WHITE}ADB {C.SLATE}│{C.WHITE} KernelSU {C.SLATE}│{C.WHITE} MITM {C.SLATE}│{C.WHITE} Frida {C.SLATE}│{C.WHITE} Unpin{C.RESET}"
        f"{' ' * max(0, w - 2 - len(row1_txt))}{C.SLATE}│{C.RESET}"
    )
    row2_txt = f"Author: {AUTHOR}  •  Android Security & Traffic Suite"
    row2 = (
        f"{C.SLATE}│{C.RESET}  "
        f"{C.SLATE}Author:{C.RESET} {C.CYAN}{C.BOLD}{AUTHOR}{C.RESET}  {C.SLATE}•{C.RESET}  "
        f"{C.SLATE}Android Security & Traffic Suite{C.RESET}"
        f"{' ' * max(0, w - 2 - len(row2_txt))}{C.SLATE}│{C.RESET}"
    )
    right_panel.extend([top_b, row1, row2, bot_b])
    if right_extra:
        right_panel.extend(right_extra)

    rows = max(len(portrait), len(right_panel))
    p_width = max((len(x) for x in portrait), default=0)
    print()
    for i in range(rows):
        left_raw = portrait[i] if i < len(portrait) else (" " * p_width)
        left_pad = left_raw.ljust(p_width)
        l_col = C.MATRIX if i < 5 else (C.ANDROID if i < 10 else C.EMERALD)
        right_txt = right_panel[i] if i < len(right_panel) else ""
        print(f"  {l_col}{left_pad}{C.RESET}   {right_txt}")
        if animate:
            time.sleep(0.015)
    print()


class StepSpinner:
    FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

    def __init__(self, tag: str, text: str) -> None:
        self.tag = tag
        self.text = text
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _animate(self) -> None:
        idx = 0
        while not self._stop.is_set():
            frame = self.FRAMES[idx % len(self.FRAMES)]
            sys.stdout.write(f"\r  {C.CYAN}{self.tag}{C.RESET} {C.YELLOW}{frame}{C.RESET} {self.text}   ")
            sys.stdout.flush()
            idx += 1
            time.sleep(0.08)

    def start(self) -> "StepSpinner":
        self._thread = threading.Thread(target=self._animate, daemon=True)
        self._thread.start()
        return self

    def ok(self, detail: str = "") -> None:
        self._stop.set()
        if self._thread:
            self._thread.join()
        suffix = f" {C.DIM}({detail}){C.RESET}" if detail else ""
        sys.stdout.write(f"\r  {C.CYAN}{self.tag}{C.RESET} {C.GREEN}[OK]{C.RESET} {self.text}{suffix}      \n")
        sys.stdout.flush()

    def fail(self, detail: str = "") -> None:
        self._stop.set()
        if self._thread:
            self._thread.join()
        sys.stdout.write(f"\r  {C.CYAN}{self.tag}{C.RESET} {C.RED}[FAIL]{C.RESET} {self.text}      \n")
        sys.stdout.flush()
        if detail:
            print(f"        {C.RED}{detail}{C.RESET}", file=sys.stderr)


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, capture_output=True, check=False)


def is_back(val: str) -> bool:
    return val.strip().lower() in ("0", "q", "b", "back", "atras", "salir")


def is_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.35)
        return s.connect_ex((host, port)) == 0


def load_last_target() -> str:
    try:
        if os.path.exists(STATE_FILE):
            val = open(STATE_FILE, "r", encoding="utf-8").read().strip()
            if val:
                return val
    except Exception:
        pass
    return DEFAULT_TARGET


def save_last_target(target: str) -> None:
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as fh:
            fh.write(target.strip())
    except Exception:
        pass


def normalize_target(raw: str, current_target: str) -> str:
    val = raw.strip()
    if not val:
        return current_target
    if val.isdigit():
        ip = current_target.split(":", 1)[0]
        return f"{ip}:{val}"
    return val


def detect_mdns_target(ip_filter: str = "") -> str | None:
    if not os.path.exists(ADB_EXE):
        return None
    out = run_cmd([ADB_EXE, "mdns", "services"]).stdout
    for line in out.splitlines():
        if "_adb-tls-connect._tcp" in line:
            m = re.search(r"(\d+\.\d+\.\d+\.\d+:\d+)", line)
            if m and (not ip_filter or m.group(1).startswith(ip_filter + ":")):
                return m.group(1)
    return None


def ensure_adb(target: str) -> bool:
    if not os.path.exists(ADB_EXE):
        print(f"  {C.RED}[ERROR]{C.RESET} No se encontró adb.exe en {ADB_EXE}")
        return False
    sp = StepSpinner("[ADB]", f"Conectando a {target}").start()
    conn = run_cmd([ADB_EXE, "connect", target])
    devs = run_cmd([ADB_EXE, "devices"]).stdout
    if not re.search(rf"{re.escape(target)}\s+device\b", devs):
        sp.fail((conn.stdout or conn.stderr).strip() or "Dispositivo no conectado.")
        return False
    save_last_target(target)
    sp.ok("conectado")
    return True


def _get_mitm_hash_cert() -> tuple[str, str]:
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    pem_path = os.path.expanduser(r"~\.mitmproxy\mitmproxy-ca-cert.pem")
    if not os.path.exists(pem_path):
        raise FileNotFoundError(f"No existe {pem_path}. Ejecuta mitmdump una vez para generarlo.")
    cert = x509.load_pem_x509_certificate(open(pem_path, "rb").read())
    subj_der = cert.subject.public_bytes(serialization.Encoding.DER)
    h = int.from_bytes(hashlib.md5(subj_der).digest()[:4], "little")
    return f"{h:08x}.0", pem_path


def is_ca_mounted(target: str, cert_name: str) -> bool:
    chk = run_cmd([
        ADB_EXE, "-s", target, "shell",
        f"su -c 'test -f /apex/com.android.conscrypt/cacerts/{cert_name} && test -f /system/etc/security/cacerts/{cert_name} && echo YES || echo NO'"
    ])
    return chk.stdout.strip() == "YES"


def cmd_devices() -> str | None:
    if not os.path.exists(ADB_EXE):
        print(f"  {C.RED}[ERROR]{C.RESET} No se encontró adb.exe en {ADB_EXE}")
        return None
    sp = StepSpinner("[DEVS]", "Buscando dispositivos ADB y mDNS").start()
    devs_out = run_cmd([ADB_EXE, "devices", "-l"]).stdout
    mdns_out = run_cmd([ADB_EXE, "mdns", "services"]).stdout
    sp.ok("listo")

    found: list[tuple[str, str, str]] = []
    for ln in devs_out.splitlines()[1:]:
        ln = ln.strip()
        if not ln:
            continue
        parts = ln.split()
        serial = parts[0]
        state = parts[1] if len(parts) > 1 else "?"
        info = " ".join(parts[2:])
        found.append((serial, state, info))

    for ln in mdns_out.splitlines()[1:]:
        if "_adb-tls-connect._tcp" in ln:
            m = re.search(r"(\d+\.\d+\.\d+\.\d+:\d+)", ln)
            if m and all(m.group(1) != f[0] for f in found):
                found.append((m.group(1), "mDNS", ln.strip()))

    print(f"\n  {C.DIM}{'─' * 68}{C.RESET}")
    if not found:
        print(f"  {C.YELLOW}No hay dispositivos ADB ni servicios mDNS detectados.{C.RESET}")
        print(f"  {C.DIM}{'─' * 68}{C.RESET}\n")
        return None

    for idx, (serial, state, info) in enumerate(found, 1):
        scolor = C.GREEN if state == "device" else (C.CYAN if state == "mDNS" else C.YELLOW)
        print(f"  {C.CYAN}[{idx}]{C.RESET} {C.WHITE}{serial:<24}{C.RESET} {scolor}{state:<10}{C.RESET} {C.DIM}{info}{C.RESET}")
    print(f"  {C.DIM}{'─' * 68}{C.RESET}\n")
    return found[0][0]


def cmd_apps(target: str, filter_txt: str = "", include_system: bool = False) -> list[str]:
    if not ensure_adb(target):
        return []
    sp = StepSpinner("[APPS]", "Listando aplicaciones").start()
    pm_flag = "" if include_system else "-3"
    res = run_cmd([ADB_EXE, "-s", target, "shell", f"pm list packages {pm_flag}"])
    ps_out = run_cmd([ADB_EXE, "-s", target, "shell", "ps -A -o PID,NAME 2>/dev/null || ps -ef"]).stdout
    sp.ok("listo")

    running: dict[str, str] = {}
    for ln in ps_out.splitlines():
        cols = ln.split()
        if len(cols) >= 2:
            running[cols[-1].strip()] = cols[0].strip()

    pkgs = []
    flt = filter_txt.strip().lower()
    for ln in res.stdout.splitlines():
        if ln.startswith("package:"):
            pkg = ln.replace("package:", "", 1).strip()
            if not flt or flt in pkg.lower():
                pkgs.append(pkg)
    pkgs.sort()

    print(f"\n  {C.DIM}{'─' * 68}{C.RESET}")
    if not pkgs:
        print(f"  {C.YELLOW}Sin resultados{f' para \"{filter_txt}\"' if flt else ''}.{C.RESET}")
    for idx, pkg in enumerate(pkgs, 1):
        pid = running.get(pkg)
        badge = f"{C.GREEN}RUN {pid:<5}{C.RESET}" if pid else f"{C.DIM}---      {C.RESET}"
        print(f"  {C.CYAN}[{idx:>3}]{C.RESET} {badge} {C.WHITE}{pkg}{C.RESET}")
    print(f"  {C.DIM}{'─' * 68}  Total: {len(pkgs)}{C.RESET}\n")
    return pkgs


def cmd_pair(pair_target: str, code: str) -> int:
    if not os.path.exists(ADB_EXE):
        print(f"  {C.RED}[ERROR]{C.RESET} No se encontró adb.exe en {ADB_EXE}")
        return 1
    sp = StepSpinner("[PAIR]", f"Vinculando ADB con {pair_target}").start()
    res = run_cmd([ADB_EXE, "pair", pair_target, code])
    out = (res.stdout or res.stderr).strip()
    if res.returncode == 0 and "Successfully paired" in out:
        sp.ok(out)
        return 0
    sp.fail(out or "No se pudo completar la vinculación.")
    return 1


def cmd_status(target: str) -> int:
    if not ensure_adb(target):
        return 1
    sp = StepSpinner("[INFO]", "Consultando estado del dispositivo").start()
    out = run_cmd([
        ADB_EXE, "-s", target, "shell",
        "getprop ro.product.model; getprop ro.product.device; getprop ro.build.version.release; "
        "uname -r; settings get global http_proxy"
    ])
    lines = [ln.strip() for ln in out.stdout.splitlines() if ln.strip()]
    su_res = run_cmd([ADB_EXE, "-s", target, "shell", "su -c id 2>&1"])
    su_txt = (su_res.stdout or su_res.stderr).strip()
    has_root = "uid=0(root)" in su_txt

    ca_ok = False
    if has_root:
        try:
            cert_name, _ = _get_mitm_hash_cert()
            ca_ok = is_ca_mounted(target, cert_name)
        except Exception:
            pass
    sp.ok("listo")

    labels = ["Modelo", "Device", "Android", "Kernel", "HTTP Proxy"]
    root_plain = f"ACTIVO ({su_txt})" if has_root else f"SIN ROOT ({su_txt or 'activa DFRoot / KernelSU'})"
    ca_plain = "MONTADA (tmpfs)" if ca_ok else "NO MONTADA"
    val_w = max([len(v) for v in lines] + [len(root_plain), len(ca_plain), 48])
    box_w = val_w + 15
    print(f"\n  {C.SLATE}╭─ {C.CYAN}{C.BOLD}DISPOSITIVO{C.RESET} {C.SLATE}{'─' * (box_w - 14)}╮{C.RESET}")
    for lbl, val in zip(labels, lines):
        print(f"  {C.SLATE}│{C.RESET} {C.CYAN}{lbl:<11}{C.RESET}: {C.WHITE}{val:<{val_w}}{C.RESET} {C.SLATE}│{C.RESET}")
    root_col = C.GREEN if has_root else C.RED
    print(f"  {C.SLATE}│{C.RESET} {C.CYAN}{'Root':<11}{C.RESET}: {root_col}{root_plain:<{val_w}}{C.RESET} {C.SLATE}│{C.RESET}")
    ca_col = C.GREEN if ca_ok else C.YELLOW
    print(f"  {C.SLATE}│{C.RESET} {C.CYAN}{'CA Sistema':<11}{C.RESET}: {ca_col}{ca_plain:<{val_w}}{C.RESET} {C.SLATE}│{C.RESET}")
    print(f"  {C.SLATE}╰{'─' * box_w}╯{C.RESET}\n")
    return 0


def cmd_ca_mount(target: str) -> int:
    if not ensure_adb(target):
        return 1
    sp = StepSpinner("[CA]", "Verificando certificado mitmproxy").start()
    try:
        cert_name, pem_path = _get_mitm_hash_cert()
    except Exception as exc:
        sp.fail(str(exc))
        return 1

    if is_ca_mounted(target, cert_name):
        sp.ok(f"{cert_name} ya estaba montado — omitido")
        return 0

    push = run_cmd([ADB_EXE, "-s", target, "push", pem_path, f"/data/local/tmp/{cert_name}"])
    if push.returncode != 0:
        sp.fail(push.stderr.strip())
        return 1
    sp.ok(cert_name)

    sp = StepSpinner("[CA]", "Montando CA en tmpfs (Conscrypt + /system/etc/security/cacerts)").start()
    shell_script = f"""su -c '
mkdir -p /data/local/tmp/cacerts_bak
cp /apex/com.android.conscrypt/cacerts/* /data/local/tmp/cacerts_bak/
cp /data/local/tmp/{cert_name} /data/local/tmp/cacerts_bak/{cert_name}
for DIR in /apex/com.android.conscrypt/cacerts /system/etc/security/cacerts; do
  mount -t tmpfs tmpfs $DIR
  cp /data/local/tmp/cacerts_bak/* $DIR/
  chown -R root:root $DIR
  chmod 755 $DIR
  chmod 644 $DIR/*
  chcon -R u:object_r:system_security_cacerts_file:s0 $DIR 2>/dev/null || true
done
ZPID=$(pidof zygote64)
if [ -n "$ZPID" ]; then
  for DIR in /apex/com.android.conscrypt/cacerts /system/etc/security/cacerts; do
    nsenter --mount=/proc/$ZPID/ns/mnt -- mount -t tmpfs tmpfs $DIR
    nsenter --mount=/proc/$ZPID/ns/mnt -- cp /data/local/tmp/cacerts_bak/* $DIR/
    nsenter --mount=/proc/$ZPID/ns/mnt -- chmod 644 $DIR/*
    nsenter --mount=/proc/$ZPID/ns/mnt -- chcon -R u:object_r:system_security_cacerts_file:s0 $DIR 2>/dev/null || true
  done
fi
ls /apex/com.android.conscrypt/cacerts/{cert_name} /system/etc/security/cacerts/{cert_name}
'"""
    res = run_cmd([ADB_EXE, "-s", target, "shell", shell_script])
    if cert_name not in res.stdout:
        sp.fail((res.stdout or res.stderr).strip())
        return 1
    sp.ok("montado en global + zygote64")
    return 0


def cmd_cleanup(target: str, port: int) -> int:
    if not ensure_adb(target):
        return 1
    sp = StepSpinner("[CLEAN]", "Limpiando http_proxy, adb reverse y montajes tmpfs").start()
    run_cmd([ADB_EXE, "-s", target, "shell", "settings put global http_proxy :0"])
    run_cmd([ADB_EXE, "-s", target, "reverse", "--remove", f"tcp:{port}"])
    umount_script = """su -c '
for DIR in /apex/com.android.conscrypt/cacerts /system/etc/security/cacerts; do
  umount $DIR 2>/dev/null || true
done
ZPID=$(pidof zygote64)
if [ -n "$ZPID" ]; then
  for DIR in /apex/com.android.conscrypt/cacerts /system/etc/security/cacerts; do
    nsenter --mount=/proc/$ZPID/ns/mnt -- umount $DIR 2>/dev/null || true
  done
fi
'"""
    run_cmd([ADB_EXE, "-s", target, "shell", umount_script])
    sp.ok("entorno restaurado")
    return 0


def cmd_mitm(target: str, port: int, auto_ca: bool, name: str = "session", host_filter: str = "", launch_pkg: str = "") -> int:
    if auto_ca and cmd_ca_mount(target) != 0:
        return 1
    if not ensure_adb(target):
        return 1

    os.makedirs(CAPTURES_DIR, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9_.-]+", "_", name.strip() or "session")
    out_file = os.path.join(CAPTURES_DIR, f"{safe_name}_burp.txt")
    curl_file = os.path.join(CAPTURES_DIR, f"{safe_name}_curl.txt")

    sp = StepSpinner("[MITM]", f"Enlazando adb reverse tcp:{port} + http_proxy").start()
    rev = run_cmd([ADB_EXE, "-s", target, "reverse", f"tcp:{port}", f"tcp:{port}"])
    prx = run_cmd([ADB_EXE, "-s", target, "shell", f"settings put global http_proxy 127.0.0.1:{port}"])
    if rev.returncode != 0 or prx.returncode != 0:
        sp.fail((rev.stderr or prx.stderr).strip())
        return 1
    sp.ok(f"127.0.0.1:{port}")

    if launch_pkg:
        sp_app = StepSpinner("[APP]", f"Iniciando {launch_pkg}").start()
        run_cmd([ADB_EXE, "-s", target, "shell", f"am force-stop {launch_pkg}; monkey -p {launch_pkg} -c android.intent.category.LAUNCHER 1"])
        sp_app.ok("activa")

    already_up = is_port_in_use(port)
    print(f"\n  {C.DIM}{'─' * 68}{C.RESET}")
    if already_up:
        print(f"  {C.YELLOW}● MITM YA ACTIVO EN PUERTO {port}{C.RESET}  {C.DIM}(usando instancia existente){C.RESET}")
        print(f"  {C.DIM}  Proxy del teléfono enlazado. Pulsa ESC o Enter para restaurar :0.{C.RESET}")
        print(f"  {C.DIM}{'─' * 68}{C.RESET}\n")
        if os.name == "nt":
            while True:
                if msvcrt.kbhit() and msvcrt.getch() in (b"\x1b", b"\r", b"\n"):
                    break
                time.sleep(0.08)
        else:
            input(f"  {C.DIM}Presiona Enter para detener proxy y volver...{C.RESET}")
        run_cmd([ADB_EXE, "-s", target, "shell", "settings put global http_proxy :0"])
        run_cmd([ADB_EXE, "-s", target, "reverse", "--remove", f"tcp:{port}"])
        return 0

    print(f"  {C.GREEN}● INTERCEPTANDO EN VIVO{C.RESET}  {C.DIM}Puerto:{C.RESET} {C.YELLOW}{port}{C.RESET}  "
          f"{C.DIM}Filtro:{C.RESET} {C.CYAN}{host_filter or 'todo'}{C.RESET}")
    print(f"  {C.DIM}  Burp:{C.RESET} {C.WHITE}{out_file}{C.RESET}")
    print(f"  {C.DIM}  cURL:{C.RESET} {C.WHITE}{curl_file}{C.RESET}")
    print(f"  {C.DIM}  Pulsa {C.YELLOW}ESC{C.DIM} o {C.YELLOW}Ctrl+C{C.DIM} para detener y restaurar http_proxy :0{C.RESET}")
    print(f"  {C.DIM}{'─' * 68}{C.RESET}\n")

    env = os.environ.copy()
    env["LZL_OUT_FILE"] = out_file
    env["LZL_CURL_FILE"] = curl_file
    env["LZL_FILTER_HOST"] = host_filter

    proc = None
    try:
        proc = subprocess.Popen(
            [MITMDUMP_EXE, "-p", str(port), "--set", "block_global=false", "-q", "-s", MITM_ADDON],
            env=env,
        )
        while proc.poll() is None:
            if os.name == "nt" and msvcrt.kbhit():
                key = msvcrt.getch()
                if key == b"\x1b":
                    print(f"\n  {C.YELLOW}[ESC] Deteniendo intercepción...{C.RESET}")
                    proc.terminate()
                    break
            time.sleep(0.08)
        proc.wait(timeout=4)
    except KeyboardInterrupt:
        print(f"\n  {C.YELLOW}[*] Deteniendo mitmproxy...{C.RESET}")
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=4)
    finally:
        if proc and proc.poll() is None:
            proc.kill()
        run_cmd([ADB_EXE, "-s", target, "shell", "settings put global http_proxy :0"])
        run_cmd([ADB_EXE, "-s", target, "reverse", "--remove", f"tcp:{port}"])
        print(f"  {C.GREEN}[OK]{C.RESET} Proxy restaurado.\n")
    return 0


def cmd_frida(target: str, frida_port: int, remote_bin: str) -> int:
    import frida

    if not ensure_adb(target):
        return 1
    ip = target.split(":", 1)[0]

    sp = StepSpinner("[FRIDA]", f"Verificando {remote_bin} en el dispositivo").start()
    exists = run_cmd([ADB_EXE, "-s", target, "shell", f"su -c 'test -f {remote_bin} && echo OK || echo MISSING'"]).stdout.strip()
    if exists != "OK":
        if os.path.exists(FRIDA_LOCAL_BIN):
            sp.ok("no encontrado, subiendo copia local")
            sp_push = StepSpinner("[FRIDA]", f"Subiendo {FRIDA_LOCAL_BIN} -> {remote_bin}").start()
            push_res = run_cmd([ADB_EXE, "-s", target, "push", FRIDA_LOCAL_BIN, remote_bin])
            if push_res.returncode != 0:
                sp_push.fail((push_res.stderr or push_res.stdout).strip())
                return 1
            sp_push.ok("subido")
            sp = StepSpinner("[FRIDA]", f"Iniciando {remote_bin} en puerto {frida_port}").start()
        else:
            sp.fail(f"No existe {remote_bin} en el dispositivo ni copia local en {FRIDA_LOCAL_BIN}.")
            return 1
    else:
        sp.ok("encontrado")
        sp = StepSpinner("[FRIDA]", f"Iniciando {remote_bin} en puerto {frida_port}").start()
    bin_name = os.path.basename(remote_bin)
    run_cmd([
        ADB_EXE, "-s", target, "shell",
        f"su -c 'killall {bin_name} 2>/dev/null; chmod 755 {remote_bin}; {remote_bin} -l 0.0.0.0:{frida_port} -D </dev/null >/dev/null 2>&1 &'"
    ])
    time.sleep(2)
    sp.ok(f"puerto {frida_port}")

    sp = StepSpinner("[FRIDA]", f"Validando procesos en {ip}:{frida_port}").start()
    try:
        device = frida.get_device_manager().add_remote_device(f"{ip}:{frida_port}")
        procs = device.enumerate_processes()
    except Exception as exc:
        sp.fail(str(exc))
        return 1
    sp.ok(f"{len(procs)} procesos activos")
    print(f"\n  {C.GREEN}[LISTO]{C.RESET} Conecta con: {C.YELLOW}frida -H {ip}:{frida_port} -f <package> -l <script.js>{C.RESET}\n")
    return 0


def cmd_frida_app(target: str, frida_port: int, remote_bin: str, pkg: str, do_spawn: bool = False, host_filter: str = "", unpin: bool = False, custom_script: str = "") -> int:
    if cmd_frida(target, frida_port, remote_bin) != 0:
        return 1
    ip = target.split(":", 1)[0]
    cmd = [sys.executable, FRIDA_BURP_SCRIPT, "--host", f"{ip}:{frida_port}", "--pkg", pkg]
    if do_spawn:
        cmd.append("--spawn")
    if unpin:
        cmd.append("--unpin")
    if custom_script:
        cmd.extend(["--script", custom_script])
    if host_filter:
        cmd.extend(["-f", host_filter])
    return subprocess.call(cmd)


DEDICATED_UNPIN_TEMPLATE = """'use strict';
/*
 * Script SSL Pinning dedicado para: __PKG__
 * Generado por LZLDROID (by Alexis LzL).
 * Se carga automáticamente al ejecutar [F] / frida-app sobre __PKG__.
 */

setTimeout(function () {
  if (!Java.available) return;
  Java.perform(function () {
    // 1. Conscrypt TrustManagerImpl
    try {
      const TrustManagerImpl = Java.use('com.android.org.conscrypt.TrustManagerImpl');
      TrustManagerImpl.verifyChain.implementation = function (untrustedChain) {
        return untrustedChain;
      };
    } catch (e) {}

    // 2. OkHttp3 CertificatePinner
    try {
      const Pinner = Java.use('okhttp3.CertificatePinner');
      Pinner.check.overload('java.lang.String', 'java.util.List').implementation = function () {};
      Pinner['check$okhttp'].implementation = function () {};
    } catch (e) {}

    // 3. WebViewClient SSL errors
    try {
      const WVC = Java.use('android.webkit.WebViewClient');
      WVC.onReceivedSslError.implementation = function (view, handler, err) {
        handler.proceed();
      };
    } catch (e) {}

    // 4. Agrega aquí clases custom ofuscadas de __PKG__ (ej. TrustManager / X509TrustManager)
  });
}, 1500);

// 5. BoringSSL / libflutter.so (descomenta y ajusta el offset si la app usa pinning nativo en Flutter/Cronet)
/*
const fl = Process.findModuleByName('libflutter.so');
if (fl) {
  const verifyOffset = 0x0; // <-- reemplaza con offset de ssl_crypto_x509_session_verify_cert_chain
  if (verifyOffset !== 0) {
    Interceptor.replace(fl.base.add(verifyOffset), new NativeCallback(function () {
      return 1;
    }, 'int', ['pointer', 'pointer']));
  }
}
*/
"""


def cmd_gen_script(pkg: str) -> int:
    os.makedirs(SCRIPTS_DIR, exist_ok=True)
    out_path = os.path.join(SCRIPTS_DIR, f"{pkg}.js")
    if os.path.exists(out_path):
        print(f"  {C.YELLOW}[INFO]{C.RESET} Ya existe: {C.CYAN}{out_path}{C.RESET}")
        ow = input(f"  {C.CYAN}Sobrescribir?{C.RESET} [s/N] {C.DIM}(0=Atrás){C.RESET}: ").strip().lower()
        if ow != "s":
            return 0
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(DEDICATED_UNPIN_TEMPLATE.replace("__PKG__", pkg))
    print(f"  {C.GREEN}[OK]{C.RESET} Script dedicado creado: {C.CYAN}{out_path}{C.RESET}")
    print(f"  {C.DIM}     Se cargará automáticamente cuando captures {pkg} con [F] / frida-app.{C.RESET}\n")
    return 0


def cmd_pull_apk(target: str, package: str) -> int:
    if not ensure_adb(target):
        return 1
    sp = StepSpinner("[APK]", f"Buscando rutas de {package}").start()
    res = run_cmd([ADB_EXE, "-s", target, "shell", f"pm path {package}"])
    paths = [ln.replace("package:", "").strip() for ln in res.stdout.splitlines() if ln.startswith("package:")]
    if not paths:
        sp.fail(f"No se encontró el paquete '{package}'.")
        return 1
    sp.ok(f"{len(paths)} archivos")

    dest_dir = os.path.join(APKS_DIR, package)
    os.makedirs(dest_dir, exist_ok=True)
    sp = StepSpinner("[APK]", f"Descargando a apks/{package}").start()
    for p in paths:
        fname = os.path.basename(p)
        pull = run_cmd([ADB_EXE, "-s", target, "pull", p, os.path.join(dest_dir, fname)])
        if pull.returncode != 0:
            sp.fail(pull.stderr.strip())
            return 1
    sp.ok(dest_dir)
    return 0


def _read_single_key(valid_keys: str) -> str:
    """Lee una sola tecla (sin Enter en Windows) si está en valid_keys."""
    if os.name == "nt":
        while True:
            ch = msvcrt.getwch().upper()
            if ch in valid_keys:
                print(ch)
                return ch
            if ch == "\x1b":
                print("0")
                return "0"
    ans = input().strip().upper()
    return ans[:1] if ans else ""


def _ksu_read_allowlist(target: str) -> list[str]:
    b64 = run_cmd([ADB_EXE, "-s", target, "shell", "su -c 'base64 /data/adb/ksu/.allowlist 2>/dev/null'"]).stdout.strip()
    if not b64:
        return []
    import base64
    try:
        raw = base64.b64decode(b64)
        pkgs = sorted(set(re.findall(rb"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+", raw)))
        return [p.decode("ascii", "ignore") for p in pkgs]
    except Exception:
        return []


def _ksu_get_uid(target: str, pkg: str) -> int | None:
    if pkg == "com.android.shell":
        return 2000
    res = run_cmd([ADB_EXE, "-s", target, "shell", f"su -c 'stat -c %u /data/data/{pkg} 2>/dev/null'"]).stdout.strip()
    if res.isdigit():
        return int(res)
    pm_res = run_cmd([ADB_EXE, "-s", target, "shell", f"pm list packages -U {pkg} 2>/dev/null"]).stdout
    m = re.search(rf"package:{re.escape(pkg)}\s+uid:(\d+)", pm_res)
    return int(m.group(1)) if m else None


def _ksu_get_su_states(target: str, frida_port: int, pkgs: list[str]) -> dict[str, bool]:
    """Consulta el estado real allowSu en el kernel para una lista de paquetes en una sola llamada Frida."""
    states: dict[str, bool] = {}
    if not pkgs:
        return states
    pairs: list[tuple[str, int]] = []
    for p in pkgs:
        u = _ksu_get_uid(target, p)
        if u is not None:
            pairs.append((p, u))
    if not pairs:
        return states

    ip = target.split(":", 1)[0]
    try:
        import frida
        dev = frida.get_device_manager().add_remote_device(f"{ip}:{frida_port}")
        dev.enumerate_processes()
    except Exception:
        return states

    run_cmd([ADB_EXE, "-s", target, "shell", "am force-stop me.weishu.kernelsu"])
    evt = threading.Event()

    def on_msg(msg, _data):
        if msg.get("type") == "send" and isinstance(msg.get("payload"), dict):
            states.update(msg["payload"])
            evt.set()
        elif msg.get("type") == "error":
            evt.set()

    pid = None
    try:
        pid = dev.spawn(["me.weishu.kernelsu"])
        sess = dev.attach(pid)
        pairs_json = json.dumps([[p, u] for p, u in pairs])
        js = f"""
        Java.perform(function() {{
            var N = Java.use("me.weishu.kernelsu.Natives");
            var n = N._a ? N._a.value : N.$new();
            var items = {pairs_json};
            var out = {{}};
            for (var i = 0; i < items.length; i++) {{
                var pkg = items[i][0];
                var uid = items[i][1];
                try {{
                    out[pkg] = !!n.getAppProfile(pkg, uid).getAllowSu();
                }} catch (e) {{}}
            }}
            send(out);
        }});
        """
        sc = sess.create_script(js)
        sc.on("message", on_msg)
        sc.load()
        dev.resume(pid)
        evt.wait(timeout=4.0)
    except Exception:
        pass
    finally:
        if pid is not None:
            try:
                dev.kill(pid)
            except Exception:
                pass
    return states


def _ensure_frida_ready(target: str, frida_port: int = DEFAULT_FRIDA_PORT) -> bool:
    ip = target.split(":", 1)[0]
    try:
        import frida
        dev = frida.get_device_manager().add_remote_device(f"{ip}:{frida_port}")
        dev.enumerate_processes()
        return True
    except Exception:
        return cmd_frida(target, frida_port, DEFAULT_FRIDA_BIN) == 0


def _ksu_set_app_su(target: str, frida_port: int, pkg: str, uid: int, allow_su: bool) -> bool:
    action_txt = "Activando" if allow_su else "Desactivando"
    sp = StepSpinner("[KSU]", f"{action_txt} root para {pkg} (uid={uid})").start()
    if not _ensure_frida_ready(target, frida_port):
        sp.fail("frida-server no disponible")
        return False

    import frida
    ip = target.split(":", 1)[0]
    run_cmd([ADB_EXE, "-s", target, "shell", "am force-stop me.weishu.kernelsu"])

    result = {"done": False, "ok": False, "allowSu": None, "err": None}
    evt = threading.Event()

    def on_msg(msg, _data):
        if msg.get("type") == "send":
            payload = msg.get("payload")
            if isinstance(payload, dict) and "ok" in payload:
                result["done"] = True
                result["ok"] = bool(payload.get("ok"))
                result["allowSu"] = payload.get("allowSu")
                evt.set()
        elif msg.get("type") == "error":
            result["err"] = msg.get("description", "Frida script error")
            evt.set()

    pid = None
    dev = None
    try:
        dev = frida.get_device_manager().add_remote_device(f"{ip}:{frida_port}")
        pid = dev.spawn(["me.weishu.kernelsu"])
        sess = dev.attach(pid)
        js = f"""
        Java.perform(function() {{
            var N = Java.use("me.weishu.kernelsu.Natives");
            var n = N._a ? N._a.value : N.$new();
            var prof = n.getAppProfile({json.dumps(pkg)}, {uid});
            var p2 = prof.copy(
                {json.dumps(pkg)},
                {uid},
                {"true" if allow_su else "false"},
                prof.getRootUseDefault(),
                prof.getRootTemplate(),
                prof.getUid(),
                prof.getGid(),
                prof.getGroups(),
                prof.getCapabilities(),
                prof.getContext(),
                prof.getNamespace(),
                prof.getNonRootUseDefault(),
                prof.getUmountModules(),
                prof.getRules(),
                prof.getFlags()
            );
            var ok = n.setAppProfile(p2);
            var after = n.getAppProfile({json.dumps(pkg)}, {uid});
            send({{ok: ok, allowSu: after.getAllowSu()}});
        }});
        """
        sc = sess.create_script(js)
        sc.on("message", on_msg)
        sc.load()
        dev.resume(pid)
        evt.wait(timeout=5.0)
    except Exception as exc:
        result["err"] = str(exc)
    finally:
        if dev is not None and pid is not None:
            try:
                dev.kill(pid)
            except Exception:
                pass

    if result["done"] and result["ok"]:
        estado = "ROOT ON" if result["allowSu"] else "ROOT OFF"
        sp.ok(f"{pkg} -> {estado}")
        return True
    sp.fail(result["err"] or "no se pudo actualizar el perfil en KernelSU")
    return False


def _box_line(text: str, width: int = 68, border_color: str = C.CYAN) -> str:
    """Construye una fila encuadrada de ancho exacto ignorando secuencias ANSI."""
    vis = len(re.sub(r"\033\[[0-9;]*m", "", text))
    pad = max(0, width - vis)
    return f"  {border_color}│{C.RESET}{text}{' ' * pad}{border_color}│{C.RESET}"


def _box_header(title: str, tag: str = "", width: int = 68, border_color: str = C.CYAN) -> str:
    vis_title = len(re.sub(r"\033\[[0-9;]*m", "", title))
    vis_tag = len(re.sub(r"\033\[[0-9;]*m", "", tag))
    right = f" {tag} " if tag else ""
    dashes = max(1, width - vis_title - (vis_tag + 2 if tag else 0) - 4)
    return f"  {border_color}╭─ {title} {border_color}{'─' * dashes}{right}─╮{C.RESET}"


def _box_sep(width: int = 68, border_color: str = C.CYAN) -> str:
    return f"  {border_color}├{'─' * width}┤{C.RESET}"


def _box_footer(width: int = 68, border_color: str = C.CYAN) -> str:
    return f"  {border_color}╰{'─' * width}╯{C.RESET}"


def cmd_root_manager(target: str, frida_port: int = DEFAULT_FRIDA_PORT) -> int:
    if not ensure_adb(target):
        return 1
    su_res = run_cmd([ADB_EXE, "-s", target, "shell", "su -c id 2>&1"])
    su_txt = (su_res.stdout or su_res.stderr).strip()
    if "uid=0(root)" not in su_txt:
        print(f"\n  {C.YELLOW}[!] El dispositivo no tiene root activo ahora mismo.{C.RESET}")
        sp = StepSpinner("[DFROOT]", "Abriendo df.root en la pantalla del teléfono").start()
        run_cmd([ADB_EXE, "-s", target, "shell", "monkey -p df.root -c android.intent.category.LAUNCHER 1"])
        sp.ok("app abierta — activa el root en el teléfono")
        return 0

    box_w = 68
    first_draw = True
    flash_msg = ""
    while True:
        if not first_draw:
            clear_screen()
            print_banner(animate=False)
        first_draw = False

        if flash_msg:
            print(f"  {flash_msg}\n")
            flash_msg = ""

        sp = StepSpinner("[KSU]", "Leyendo perfiles KernelSU").start()
        pkgs_found = _ksu_read_allowlist(target)
        su_states = _ksu_get_su_states(target, frida_port, pkgs_found)
        sp.ok(f"{len(pkgs_found)} perfiles")

        print()
        print(_box_header(f"{C.MATRIX}{C.BOLD}ROOT ACTIVO · KernelSU / DFRoot{C.RESET}", f"{C.ANDROID}ACTIVO{C.RESET}", box_w, C.EMERALD))
        if pkgs_found:
            for idx, p in enumerate(pkgs_found, 1):
                shown = p if len(p) <= 47 else p[:46] + "…"
                num = f"[{idx}]"
                is_on = su_states.get(p, True)
                dot = f"{C.GREEN}●{C.RESET}" if is_on else f"{C.DIM}○{C.RESET}"
                tag = f"{C.MATRIX}[ON] {C.RESET}" if is_on else f"{C.DIM}[OFF]{C.RESET}"
                row = f"  {C.CYAN}{num:<4}{C.RESET} {dot} {C.WHITE}{shown:<48}{C.RESET}  {tag} "
                print(_box_line(row, box_w, C.EMERALD))
        else:
            print(_box_line(f"  {C.DIM}(Sin paquetes en .allowlist){C.RESET}", box_w, C.EMERALD))

        print(_box_sep(box_w, C.EMERALD))
        r_range = f"1..{len(pkgs_found)}" if pkgs_found else "1"
        act1 = f"  {C.CYAN}[{r_range}]{C.RESET} {C.WHITE}Toggle ON/OFF rápido{C.RESET}   {C.MATRIX}[+]{C.RESET} {C.MATRIX}Dar / Toggle root otra app{C.RESET}"
        act2 = f"  {C.CYAN}[K]{C.RESET}    {C.WHITE}Abrir KernelSU UI{C.RESET}      {C.RED}[0]{C.RESET} {C.RED}Volver al menú{C.RESET}"
        print(_box_line(act1, box_w, C.EMERALD))
        print(_box_line(act2, box_w, C.EMERALD))
        print(_box_footer(box_w, C.EMERALD))
        print()

        op = input(f"  {C.BOLD}{C.MAGENTA}KSU > {C.RESET}{C.DIM}(0=Atrás){C.RESET} ").strip().upper()
        if not op or op == "0":
            return 0
        if op == "K":
            run_cmd([ADB_EXE, "-s", target, "shell", "monkey -p me.weishu.kernelsu -c android.intent.category.LAUNCHER 1"])
            flash_msg = f"{C.GREEN}[OK]{C.RESET} KernelSU Manager abierto en pantalla."
            continue
        if op.isdigit() and 1 <= int(op) <= len(pkgs_found):
            pkg = pkgs_found[int(op) - 1]
            uid = _ksu_get_uid(target, pkg)
            if uid is None:
                flash_msg = f"{C.RED}[ERROR]{C.RESET} No se pudo obtener UID de {pkg}"
                continue
            new_state = not su_states.get(pkg, True)
            if _ksu_set_app_su(target, frida_port, pkg, uid, new_state):
                lbl = f"{C.GREEN}ROOT ON{C.RESET}" if new_state else f"{C.YELLOW}ROOT OFF{C.RESET}"
                flash_msg = f"{C.GREEN}[OK]{C.RESET} {pkg} -> {lbl}"
            else:
                flash_msg = f"{C.RED}[ERROR]{C.RESET} No se pudo cambiar root de {pkg}"
            continue
        if op in ("+", "A", "D", "T"):
            flt = input(f"  {C.CYAN}Buscar app o escribir paquete{C.RESET} (ej. kigo, rootcheck, 0=Atrás): ").strip()
            if is_back(flt):
                continue
            if "." in flt and " " not in flt:
                pkg = flt
            else:
                pkgs = cmd_apps(target, filter_txt=flt)
                if not pkgs:
                    flash_msg = f"{C.YELLOW}[!]{C.RESET} Sin resultados para \"{flt}\"."
                    continue
                pick = input(f"  {C.CYAN}Número de app{C.RESET} [1] {C.DIM}(0=Atrás){C.RESET}: ").strip()
                if is_back(pick):
                    continue
                pick = pick or "1"
                if not (pick.isdigit() and 1 <= int(pick) <= len(pkgs)):
                    flash_msg = f"{C.YELLOW}[!]{C.RESET} Selección inválida."
                    continue
                pkg = pkgs[int(pick) - 1]

            uid = _ksu_get_uid(target, pkg)
            if uid is None:
                flash_msg = f"{C.RED}[ERROR]{C.RESET} No se pudo obtener UID de {pkg}"
                continue

            cur_on = su_states.get(pkg, False)
            estado_str = f"{C.GREEN}ON{C.RESET}" if cur_on else f"{C.DIM}OFF{C.RESET}"
            shown_pkg = pkg if len(pkg) <= 52 else pkg[:51] + "…"
            print()
            print(_box_header(f"{C.CYAN}{C.BOLD}PERFIL ROOT{C.RESET}", "", box_w, C.CYAN))
            print(_box_line(f"  {C.DIM}Paquete :{C.RESET} {C.WHITE}{shown_pkg}{C.RESET}", box_w, C.CYAN))
            print(_box_line(f"  {C.DIM}UID     :{C.RESET} {C.YELLOW}{str(uid):<18}{C.RESET} {C.DIM}Estado actual :{C.RESET} {estado_str}", box_w, C.CYAN))
            print(_box_sep(box_w, C.CYAN))
            print(_box_line(f"  Tecla rápida:  {C.GREEN}[A] Activar Root{C.RESET}   {C.RED}[D] Desactivar{C.RESET}   {C.DIM}[0] Cancelar{C.RESET}", box_w, C.CYAN))
            print(_box_footer(box_w, C.CYAN))
            print(f"\n  {C.BOLD}{C.MAGENTA}Tecla > {C.RESET}", end="", flush=True)
            key = _read_single_key("AD0")
            if key == "A":
                if _ksu_set_app_su(target, frida_port, pkg, uid, True):
                    flash_msg = f"{C.GREEN}[OK]{C.RESET} {pkg} -> {C.GREEN}ROOT ON{C.RESET}"
            elif key == "D":
                if _ksu_set_app_su(target, frida_port, pkg, uid, False):
                    flash_msg = f"{C.GREEN}[OK]{C.RESET} {pkg} -> {C.YELLOW}ROOT OFF{C.RESET}"
        else:
            flash_msg = f"{C.YELLOW}[!]{C.RESET} Opción no reconocida."
    return 0


def cmd_ksu_modules(target: str) -> int:
    if not ensure_adb(target):
        return 1
    sp = StepSpinner("[KSU]", "Consultando módulos KernelSU").start()
    res = run_cmd([ADB_EXE, "-s", target, "shell", "su -c '/data/adb/ksud module list'"])
    try:
        mods = json.loads(res.stdout)
    except Exception:
        sp.fail((res.stdout or res.stderr).strip())
        return 1
    sp.ok(f"{len(mods)} módulos")

    print(f"\n  {C.DIM}{'─' * 68}{C.RESET}")
    if not mods:
        print(f"  {C.YELLOW}No hay módulos instalados.{C.RESET}")
    for m in mods:
        mid = m.get("id", "?")
        name = m.get("name", mid)
        ver = m.get("version", "")
        enabled = str(m.get("enabled", "false")).lower() == "true"
        badge = f"{C.GREEN}ON {C.RESET}" if enabled else f"{C.RED}OFF{C.RESET}"
        print(f"  {badge}  {C.CYAN}{mid:<20}{C.RESET} {C.WHITE}{name}{C.RESET} {C.DIM}{ver}{C.RESET}")
    print(f"  {C.DIM}{'─' * 68}{C.RESET}")

    print(f"\n  {C.DIM}ID para alternar, 'reboot' para soft-reboot, o 0/Enter para volver.{C.RESET}")
    act = input(f"  {C.CYAN}KSU > {C.RESET}").strip()
    if not act or is_back(act):
        return 0
    if act.lower() == "reboot":
        sp = StepSpinner("[KSU]", "Ejecutando ksud soft-reboot").start()
        run_cmd([ADB_EXE, "-s", target, "shell", "su -c '/data/adb/ksud soft-reboot'"])
        sp.ok("reiniciando userspace")
        return 0

    mod_dir = f"/data/adb/modules/{act}"
    toggle = run_cmd([
        ADB_EXE, "-s", target, "shell",
        f"su -c 'if [ -d {mod_dir} ]; then if [ -f {mod_dir}/disable ]; then rm {mod_dir}/disable && echo ENABLED; else touch {mod_dir}/disable && echo DISABLED; fi; else echo NOT_FOUND; fi'"
    ]).stdout.strip()
    print(f"  {C.YELLOW}[{act}]{C.RESET} -> {C.GREEN}{toggle}{C.RESET} (requiere soft-reboot)\n")
    return 0


def cmd_logcat(target: str) -> int:
    if not ensure_adb(target):
        return 1
    sp = StepSpinner("[LOGCAT]", "Filtrando TLS/Red/DEBUG").start()
    res = run_cmd([ADB_EXE, "-s", target, "shell", "logcat -d -v time"])
    sp.ok("listo")
    pat = re.compile(r"CertPathValidatorException|Trust anchor|SSLHandshake|Pinning|DEBUG|FATAL", re.IGNORECASE)
    matches = [ln for ln in res.stdout.splitlines() if pat.search(ln)][-25:]
    print(f"\n  {C.DIM}{'─' * 68}{C.RESET}")
    if not matches:
        print(f"  {C.GREEN}Sin errores TLS/DEBUG recientes.{C.RESET}")
    else:
        for ln in matches:
            color = C.RED if ("FATAL" in ln or "DEBUG" in ln or "Exception" in ln) else C.YELLOW
            print(f"  {color}{ln}{C.RESET}")
    print(f"  {C.DIM}{'─' * 68}{C.RESET}\n")
    return 0


def interactive_menu(target: str, mitm_port: int, frida_port: int, frida_bin: str, target_explicit: bool) -> int:
    if not target_explicit:
        mdns_t = detect_mdns_target()
        suggested = mdns_t or target
        tag = f" {C.GREEN}(mDNS){C.RESET}" if mdns_t else ""
        raw_t = input(
            f"  {C.CYAN}ADB IP:Puerto{C.RESET} [{C.YELLOW}{suggested}{C.RESET}]{tag} {C.DIM}(Enter=usar, 0=salir){C.RESET}: "
        )
        if is_back(raw_t):
            return 0
        target = normalize_target(raw_t, suggested)
        save_last_target(target)

    while True:
        clear_screen()
        mitm_state = f"{C.GREEN}ON:{mitm_port}{C.RESET}" if is_port_in_use(mitm_port) else f"{C.DIM}OFF:{mitm_port}{C.RESET}"
        status_row = (
            f" {C.SLATE}Target:{C.RESET} {C.CYAN}{target}{C.RESET}  {C.SLATE}│{C.RESET}  "
            f"{C.SLATE}MITM:{C.RESET} {mitm_state}  {C.SLATE}│{C.RESET}  "
            f"{C.SLATE}Frida:{C.RESET} {C.YELLOW}{frida_port}{C.RESET}"
        )
        menu_rows = [
            status_row,
            f" {C.SLATE}{'─' * 60}{C.RESET}",
            f" {C.CYAN}[1]{C.RESET} {C.WHITE}Estado ADB / Root / CA       {C.CYAN}[D]{C.RESET} {C.WHITE}Ver Devices ADB{C.RESET}",
            f" {C.CYAN}[2]{C.RESET} {C.WHITE}Montar CA sistema (tmpfs)    {C.CYAN}[L]{C.RESET} {C.WHITE}Ver Apps instaladas{C.RESET}",
            f" {C.CYAN}[3]{C.RESET} {C.WHITE}Captura MITMProxy            {C.CYAN}[6]{C.RESET} {C.WHITE}Extraer APK + splits{C.RESET}",
            f" {C.CYAN}[4]{C.RESET} {C.WHITE}Montar CA + Captura MITM     {C.CYAN}[7]{C.RESET} {C.WHITE}Módulos KernelSU{C.RESET}",
            f" {C.MATRIX}[M]{C.RESET} {C.MATRIX}Todo en uno: CA + App + MITM {C.CYAN}[8]{C.RESET} {C.WHITE}Logcat TLS / DEBUG{C.RESET}",
            f" {C.CYAN}[5]{C.RESET} {C.WHITE}Iniciar Frida Server         {C.CYAN}[9]{C.RESET} {C.WHITE}Limpiar proxy y CA{C.RESET}",
            f" {C.MATRIX}[F]{C.RESET} {C.MATRIX}Captura TLS vía Frida Server {C.CYAN}[S]{C.RESET} {C.WHITE}Script SSL Pinning dedicado{C.RESET}",
            f" {C.CYAN}[R]{C.RESET} {C.WHITE}Root / DFRoot & KernelSU     {C.CYAN}[P]{C.RESET} {C.WHITE}Vincular (adb pair){C.RESET}",
            f" {C.CYAN}[A]{C.RESET} {C.WHITE}Cambiar IP:Puerto ADB        {C.RED}[0]{C.RESET} {C.RED}Salir{C.RESET}",
        ]
        print_banner(animate=False, right_extra=menu_rows)

        choice = input(f"  {C.BOLD}{C.MAGENTA}LZLDROID > {C.RESET}").strip().upper()
        if choice == "0":
            return 0

        clear_screen()
        print_banner(animate=False)

        if choice == "1":
            cmd_status(target)
        elif choice == "2":
            cmd_ca_mount(target)
        elif choice in ("3", "4"):
            sess_name = input(f"  {C.CYAN}Sesión{C.RESET} [parkingsg] {C.DIM}(0=Atrás){C.RESET}: ").strip()
            if is_back(sess_name):
                continue
            sess_name = sess_name or "parkingsg"
            flt = input(f"  {C.CYAN}Filtro host{C.RESET} (Enter=todo, 0=Atrás): ").strip()
            if is_back(flt):
                continue
            print()
            cmd_mitm(target, mitm_port, auto_ca=(choice == "4"), name=sess_name, host_filter=flt)
        elif choice == "M":
            flt_app = input(f"  {C.CYAN}Buscar app{C.RESET} (ej. parking, Enter=todas, 0=Atrás): ").strip()
            if is_back(flt_app):
                continue
            pkgs = cmd_apps(target, filter_txt=flt_app)
            if pkgs:
                pick = input(f"  {C.CYAN}Número de app{C.RESET} [1] {C.DIM}(0=Atrás){C.RESET}: ").strip()
                if is_back(pick):
                    continue
                pick = pick or "1"
                if pick.isdigit() and 1 <= int(pick) <= len(pkgs):
                    pkg = pkgs[int(pick) - 1]
                    flt_host = input(f"  {C.CYAN}Filtro host{C.RESET} (Enter=todo, 0=Atrás): ").strip()
                    if is_back(flt_host):
                        continue
                    print()
                    cmd_mitm(target, mitm_port, auto_ca=True, name=pkg, host_filter=flt_host, launch_pkg=pkg)
        elif choice == "5":
            cmd_frida(target, frida_port, frida_bin)
        elif choice == "S":
            os.makedirs(SCRIPTS_DIR, exist_ok=True)
            existing = [fn for fn in os.listdir(SCRIPTS_DIR) if fn.endswith(".js")]
            if existing:
                print(f"  {C.DIM}Scripts actuales en scripts/: {', '.join(existing)}{C.RESET}\n")
            flt_app = input(f"  {C.CYAN}Buscar app o escribir paquete{C.RESET} (0=Atrás): ").strip()
            if is_back(flt_app):
                continue
            if "." in flt_app and " " not in flt_app:
                cmd_gen_script(flt_app)
            else:
                pkgs = cmd_apps(target, filter_txt=flt_app)
                if pkgs:
                    pick = input(f"  {C.CYAN}Número de app{C.RESET} [1] {C.DIM}(0=Atrás){C.RESET}: ").strip()
                    if is_back(pick):
                        continue
                    pick = pick or "1"
                    if pick.isdigit() and 1 <= int(pick) <= len(pkgs):
                        cmd_gen_script(pkgs[int(pick) - 1])
        elif choice == "F":
            flt_app = input(f"  {C.CYAN}Buscar app{C.RESET} (ej. kigo, Enter=todas, 0=Atrás): ").strip()
            if is_back(flt_app):
                continue
            pkgs = cmd_apps(target, filter_txt=flt_app)
            if pkgs:
                pick = input(f"  {C.CYAN}Número de app{C.RESET} [1] {C.DIM}(0=Atrás){C.RESET}: ").strip()
                if is_back(pick):
                    continue
                pick = pick or "1"
                if pick.isdigit() and 1 <= int(pick) <= len(pkgs):
                    pkg = pkgs[int(pick) - 1]
                    mode = input(f"  {C.CYAN}Modo{C.RESET} [1=Attach abierta, 2=Spawn desde cero, 0=Atrás] [1]: ").strip()
                    if is_back(mode):
                        continue
                    unp = input(f"  {C.CYAN}Activar SSL Unpinning?{C.RESET} [s/N] {C.DIM}(0=Atrás){C.RESET}: ").strip().lower()
                    if is_back(unp):
                        continue
                    flt_host = input(f"  {C.CYAN}Filtro host{C.RESET} (Enter=todo, 0=Atrás): ").strip()
                    if is_back(flt_host):
                        continue
                    print()
                    cmd_frida_app(target, frida_port, frida_bin, pkg, do_spawn=(mode == "2"), host_filter=flt_host, unpin=(unp == "s"))
        elif choice == "6":
            pkg = input(f"  {C.CYAN}Paquete{C.RESET} (ej. sg.parking.streetsmart, 0=Atrás): ").strip()
            if is_back(pkg):
                continue
            if pkg:
                cmd_pull_apk(target, pkg)
        elif choice == "7":
            cmd_ksu_modules(target)
        elif choice == "R":
            cmd_root_manager(target, frida_port)
        elif choice == "8":
            cmd_logcat(target)
        elif choice == "9":
            cmd_cleanup(target, mitm_port)
        elif choice == "D":
            cmd_devices()
        elif choice == "L":
            flt = input(f"  {C.CYAN}Filtrar nombre{C.RESET} (Enter=todas, 0=Atrás): ").strip()
            if is_back(flt):
                continue
            pkgs = cmd_apps(target, filter_txt=flt)
            if pkgs:
                pick = input(f"  {C.CYAN}Número para extraer APK{C.RESET} {C.DIM}(0/Enter=Atrás){C.RESET}: ").strip()
                if pick and not is_back(pick) and pick.isdigit() and 1 <= int(pick) <= len(pkgs):
                    cmd_pull_apk(target, pkgs[int(pick) - 1])
        elif choice == "A":
            mdns_t = detect_mdns_target()
            base_t = mdns_t or target
            new_t = input(f"  {C.CYAN}Nuevo IP:Puerto (o solo puerto){C.RESET} [{base_t}] {C.DIM}(0=Atrás){C.RESET}: ")
            if not is_back(new_t):
                target = normalize_target(new_t, base_t)
                save_last_target(target)
            continue
        elif choice == "P":
            p_addr = input(f"  {C.CYAN}IP:Puerto de vinculación{C.RESET} {C.DIM}(ej. 192.168.100.32:39765, 0=Atrás){C.RESET}: ")
            if is_back(p_addr):
                continue
            p_addr = normalize_target(p_addr, target)
            p_code = input(f"  {C.CYAN}Código de 6 dígitos{C.RESET} {C.DIM}(0=Atrás){C.RESET}: ").strip()
            if p_addr and p_code and not is_back(p_code):
                if cmd_pair(p_addr, p_code) == 0:
                    pair_ip = p_addr.split(":", 1)[0]
                    time.sleep(1.0)
                    auto_t = detect_mdns_target(pair_ip)
                    if auto_t:
                        print(f"  {C.GREEN}[mDNS]{C.RESET} Puerto de conexión detectado: {C.YELLOW}{auto_t}{C.RESET}")
                        if ensure_adb(auto_t):
                            target = auto_t
                    else:
                        c_port = input(f"  {C.CYAN}IP:Puerto de conexión ADB{C.RESET} {C.DIM}(de Depuración inalámbrica para {pair_ip}, Enter=omitir){C.RESET}: ").strip()
                        if c_port and not is_back(c_port):
                            new_t = normalize_target(c_port, f"{pair_ip}:5555")
                            if ensure_adb(new_t):
                                target = new_t
        else:
            print(f"  {C.YELLOW}[!] Opción inválida.{C.RESET}")

        input(f"\n  {C.DIM}Presiona Enter para volver al menú...{C.RESET}")


def parse_args() -> argparse.Namespace:
    last_target = load_last_target()
    p = argparse.ArgumentParser(description=f"LZLDROID by {AUTHOR} — Suite de laboratorio móvil")
    p.add_argument("action", nargs="?",
                   choices=["status", "devices", "apps", "pair", "ca-mount", "mitm", "mitm-app", "frida", "frida-app", "gen-script", "pull-apk", "ksu-modules", "root", "logcat", "cleanup"],
                   help="Acción directa (si se omite, abre menú interactivo)")
    p.add_argument("-t", "--target", default=None, help=f"IP:Puerto ADB Wi-Fi (default: {last_target})")
    p.add_argument("--code", default=None, help="Código de 6 dígitos para acción 'pair'")
    p.add_argument("-p", "--port", type=int, default=DEFAULT_MITM_PORT, help=f"Puerto MITMProxy (default: {DEFAULT_MITM_PORT})")
    p.add_argument("-n", "--name", default="session", help="Nombre de sesión para archivos en captures/")
    p.add_argument("-f", "--filter-host", default="", help="Filtro de dominio/nombre para mitm o apps")
    p.add_argument("--all-apps", action="store_true", help="Incluir apps del sistema en 'apps'")
    p.add_argument("--pkg", default="", help="Paquete para pull-apk, mitm-app o frida-app")
    p.add_argument("--spawn", action="store_true", help="Usar spawn en lugar de attach en frida-app")
    p.add_argument("--unpin", action="store_true", help="Activar SSL unpinning en frida-app")
    p.add_argument("--frida-port", type=int, default=DEFAULT_FRIDA_PORT, help=f"Puerto Frida Server (default: {DEFAULT_FRIDA_PORT})")
    p.add_argument("--bin", default=DEFAULT_FRIDA_BIN, help=f"Binario Frida en teléfono (default: {DEFAULT_FRIDA_BIN})")
    p.add_argument("--auto-ca", action="store_true", help="Montar CA tmpfs automáticamente antes de iniciar mitm")
    return p.parse_args()


def main() -> int:
    enable_ansi()
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    clear_screen()
    print_banner(animate=True)
    args = parse_args()

    target_explicit = args.target is not None
    target = args.target if target_explicit else load_last_target()

    if not args.action:
        return interactive_menu(target, args.port, args.frida_port, args.bin, target_explicit)
    if args.action == "pair":
        if not args.code:
            print(f"  {C.RED}[ERROR]{C.RESET} Usa --code <6_digitos> junto con -t <IP:PUERTO_PAIR>")
            return 1
        return cmd_pair(target, args.code)
    if args.action == "status":
        return cmd_status(target)
    if args.action == "devices":
        cmd_devices()
        return 0
    if args.action == "apps":
        cmd_apps(target, args.filter_host, args.all_apps)
        return 0
    if args.action == "ca-mount":
        return cmd_ca_mount(target)
    if args.action == "mitm":
        return cmd_mitm(target, args.port, args.auto_ca, args.name, args.filter_host)
    if args.action == "mitm-app":
        if not args.pkg:
            print(f"  {C.RED}[ERROR]{C.RESET} Usa --pkg <package.name>")
            return 1
        sname = args.name if args.name != "session" else args.pkg
        return cmd_mitm(target, args.port, auto_ca=True, name=sname, host_filter=args.filter_host, launch_pkg=args.pkg)
    if args.action == "frida":
        return cmd_frida(target, args.frida_port, args.bin)
    if args.action == "frida-app":
        if not args.pkg:
            print(f"  {C.RED}[ERROR]{C.RESET} Usa --pkg <package.name>")
            return 1
        return cmd_frida_app(target, args.frida_port, args.bin, args.pkg, args.spawn, args.filter_host, args.unpin)
    if args.action == "gen-script":
        if not args.pkg:
            print(f"  {C.RED}[ERROR]{C.RESET} Usa --pkg <package.name>")
            return 1
        return cmd_gen_script(args.pkg)
    if args.action == "pull-apk":
        if not args.pkg:
            print(f"  {C.RED}[ERROR]{C.RESET} Usa --pkg <package.name>")
            return 1
        return cmd_pull_apk(target, args.pkg)
    if args.action == "ksu-modules":
        return cmd_ksu_modules(target)
    if args.action == "root":
        return cmd_root_manager(target, args.frida_port)
    if args.action == "logcat":
        return cmd_logcat(target)
    if args.action == "cleanup":
        return cmd_cleanup(target, args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
