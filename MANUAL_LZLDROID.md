# Manual de Uso — LZLDROID Suite
**Author:** Alexis LzL

Suite minimalista de laboratorio móvil para **ADB Wi-Fi + KernelSU/DFRoot + MITMProxy + APK Pull + Frida**.

## Archivos del proyecto
- `lzldroid.py` — Consola principal interactiva y CLI.
- `mitm_addon.py` — Addon de `mitmproxy` que formatea peticiones/respuestas HTTP/HTTPS y genera comandos `curl`.
- `.lzldroid_target` — Guarda automáticamente el último `IP:Puerto` ADB utilizado.
- `captures/` — Carpeta donde se guardan `<nombre>_burp.txt` y `<nombre>_curl.txt`.
- `apks/` — Carpeta donde se descargan los APKs extraídos por paquete.
- `Frida_Server/` — Copia local de `frida-server` (`16.7.19` arm64); si el teléfono no lo tiene en `/data/local/tmp/frida-server`, la opción `[5]` lo sube automáticamente.
- `scripts/` — Incluye `lzl_sslpinning.js` (unpinning global robusto Java + nativo BoringSSL/Cronet al usar `--unpin`) y scripts dedicados por paquete (`scripts/<paquete>.js`), cargados automáticamente al usar `[F]` / `frida-app`.

---

## 1. Preparación en el teléfono (tras cada reinicio)
1. Abre **DFRoot** y activa el root temporal.
2. Abre **KernelSU Manager → Superusuario** y confirma que **Shell (`com.android.shell`)** tenga permiso de root.
3. Ve a **Configuración → Sistema → Opciones para desarrolladores → Depuración inalámbrica** y actívala.

---

## 2. Arranque rápido (modo interactivo)
Desde PowerShell dentro de `LZLDROID_TEST`:
```powershell
python .\lzldroid.py
```
Al iniciar:
- Si detecta tu teléfono por **mDNS**, te sugiere el `IP:Puerto` automáticamente.
- Puedes presionar **Enter** para aceptar, escribir **solo el puerto** (ej. `43113`) si la IP es la misma, o escribir `IP:PUERTO` completo.

---

## 3. Opciones del menú

| Opción | Qué hace |
| :--- | :--- |
| **`[1]` Estado y diagnóstico** | Conecta ADB, muestra modelo, kernel, `http_proxy` actual y valida `uid=0(root)`. |
| **`[2]` Montar CA mitmproxy (`tmpfs`)** | Sube el certificado CA de `mitmproxy` y lo monta en `/apex/com.android.conscrypt/cacerts` y `/system/etc/security/cacerts` (global + `zygote64`). |
| **`[3]` Captura MITMProxy + cURL** | Configura `adb reverse tcp:8888`, activa `http_proxy` en el teléfono y captura todo en `captures/<sesion>_burp.txt` y `_curl.txt`. Al salir con `Ctrl+C` limpia el proxy (`:0`). |
| **`[4]` Montar CA + Captura MITMProxy** | Ejecuta `[2]` y luego `[3]` en un paso. |
| **`[M]` Todo en uno (CA + App + MITM)** | Busca la app por nombre, la lista para que elijas por número, monta la CA, reinicia la app limpia y empieza a capturar su tráfico al instante. |
| **`[5]` Iniciar Frida Server** | Arranca `/data/local/tmp/frida-server` (si falta, lo sube desde `Frida_Server/`) y verifica procesos. |
| **`[F]` Captura TLS vía Frida Server** | Inicia `frida-server`, elige la app (Attach o Spawn), SSL Unpinning opcional (`--unpin`), captura HTTP/1.1 + HTTP/2 + Java (`OkHttp3`/`HttpURLConnection`/`WebView`) + `SSLKEYLOG` y extrae JWTs/headers en `captures/<app>_keys.txt` y `_keylog.log` (detener con `ESC`). |
| **`[6]` Extraer APK + splits** | Descarga `base.apk` y todos los `split_config.*.apk` de un paquete a `apks/<paquete>/`. |
| **`[7]` Módulos KernelSU / soft-reboot** | Lista módulos instalados en `/data/adb/modules`, permite activar/desactivar y ejecutar `ksud soft-reboot`. |
| **`[8]` Ver logcat TLS/DEBUG** | Muestra los últimos errores de certificados (`CertPathValidatorException`), TLS y crashes `FATAL/DEBUG`. |
| **`[9]` Limpiar proxy y desmontar CA** | Restaura `http_proxy :0`, quita `adb reverse` y desmonta los `tmpfs` de certificados. |
| **`[D]` Ver Devices ADB** | Lista todos los dispositivos ADB y servicios mDNS activos. |
| **`[L]` Ver Apps instaladas** | Lista apps de usuario (con filtro opcional y PID si está corriendo) y permite extraer su APK por número. |
| **`[A]` Cambiar IP:Puerto** | Cambia el target ADB activo. |
| **`[P]` Vincular (`adb pair`)** | Empareja un dispositivo nuevo con `IP:Puerto` de vinculación y código de 6 dígitos. |

---

## 4. Comandos directos por CLI (sin menú)

```powershell
# Todo en uno: montar CA, abrir Parking.sg y capturar en captures/sg.parking.streetsmart_burp.txt
python .\lzldroid.py mitm-app --pkg sg.parking.streetsmart

# Capturar solo peticiones hacia un dominio específico
python .\lzldroid.py mitm-app --pkg sg.parking.streetsmart -f api.parking.sg

# Ver dispositivos y apps instaladas
python .\lzldroid.py devices
python .\lzldroid.py apps -f parking

# Extraer APKs de una app
python .\lzldroid.py pull-apk --pkg sg.parking.streetsmart

# Emparejar por código de 6 dígitos
python .\lzldroid.py pair -t 192.168.100.31:37397 --code 802598

# Limpiar proxy y montajes al terminar
python .\lzldroid.py cleanup
```

---

## 5. Notas importantes
- **Detección inteligente de CA y MITM:** Si la CA ya está montada en `tmpfs`, omite el re-montaje automáticamente. Si `mitmproxy` ya está escuchando en el puerto, enlaza el proxy sin conflicto.
- **Detener intercepción:** Pulsa **`ESC`** (o `Ctrl+C`) durante la captura para detener `mitmproxy`, restaurar `http_proxy :0` y volver al menú.
- **Botón atrás (`0`):** En cualquier submenú o prompt puedes escribir `0` para regresar al menú principal sin ejecutar nada.
- **Puerto por defecto de `mitmproxy`:** `8888` (para evitar conflictos con procesos en `8080`). Si necesitas otro, usa `-p <puerto>`.
- **Tras reiniciar el teléfono:** Los montajes `tmpfs` de la CA se limpian solos; usa **`[M]`** o **`[4]`** para volver a montarlos automáticamente.
- **Si usas `adb pair` o cambias de red:** Entra a **`[P]`** o corre `lzldroid.py pair -t IP:PUERTO --code CODIGO`.
