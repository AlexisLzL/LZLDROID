'use strict';
/*
 * Script SSL Unpinning + Cronet/Conscrypt/WebView para: com.google.android.apps.walletnfcrel
 * Generado por LZLDROID (by Alexis LzL).
 * Uso directo en terminal:
 *   frida -H <IP>:27042 -f com.google.android.apps.walletnfcrel -l scripts/com.google.android.apps.walletnfcrel.js
 * O con LZLDROID:
 *   python lzldroid.py frida-app -t <IP:PUERTO> --pkg com.google.android.apps.walletnfcrel --spawn --unpin
 */

function emit(kind, title, body) {
  const msg = String(body);
  try { console.log('[' + title + '] ' + msg); } catch (e) {}
  try { send({ kind: kind, title: title, body: msg }); } catch (e) {}
}

// 1. Hook nativo ligero en libssl.so (BoringSSL / Cronet / Conscrypt)
function hookNativeSSL() {
  const mods = Process.enumerateModules().filter(function (m) {
    return /libssl\.so|libcronet|libconscrypt/i.test(m.name);
  });
  mods.forEach(function (mod) {
    ['SSL_CTX_set_verify', 'SSL_set_verify'].forEach(function (fn) {
      const addr = mod.findExportByName(fn);
      if (addr) {
        try {
          Interceptor.attach(addr, {
            onEnter: function (args) {
              args[1] = ptr(0); // SSL_VERIFY_NONE
              args[2] = ptr(0);
            }
          });
          emit('INFO', 'UNPIN', fn + ' en ' + mod.name);
        } catch (e) {}
      }
    });
  });
}

setTimeout(hookNativeSSL, 500);

// 2. Capa Java / Kotlin / Cronet / WebView
setTimeout(function () {
  if (!Java.available) return;
  Java.perform(function () {
    // 2a. Conscrypt TrustManagerImpl
    try {
      const TMI = Java.use('com.android.org.conscrypt.TrustManagerImpl');
      if (TMI.verifyChain) {
        TMI.verifyChain.implementation = function (untrustedChain) {
          return untrustedChain;
        };
      }
      if (TMI.checkTrustedRecursive) {
        TMI.checkTrustedRecursive.overloads.forEach(function (ov) {
          ov.implementation = function () {
            return Java.use('java.util.ArrayList').$new();
          };
        });
      }
      emit('INFO', 'UNPIN', 'TrustManagerImpl');
    } catch (e) {}

    // 2b. NetworkSecurityTrustManager
    try {
      const NSTM = Java.use('android.security.net.config.NetworkSecurityTrustManager');
      NSTM.checkServerTrusted.overloads.forEach(function (ov) {
        ov.implementation = function () {
          return Java.use('java.util.ArrayList').$new();
        };
      });
      emit('INFO', 'UNPIN', 'NetworkSecurityTrustManager');
    } catch (e) {}

    // 2c. OkHttp3 CertificatePinner
    try {
      const Pinner = Java.use('okhttp3.CertificatePinner');
      Pinner.check.overloads.forEach(function (ov) {
        ov.implementation = function () {};
      });
      if (Pinner['check$okhttp']) {
        Pinner['check$okhttp'].overloads.forEach(function (ov) {
          ov.implementation = function () {};
        });
      }
      emit('INFO', 'UNPIN', 'okhttp3.CertificatePinner');
    } catch (e) {}

    // 2d. Cronet (GMS / Android Connectivity / org.chromium.net)
    [
      'android.net.connectivity.org.chromium.net.ExperimentalCronetEngine$Builder',
      'android.net.connectivity.org.chromium.net.CronetEngine$Builder',
      'org.chromium.net.ExperimentalCronetEngine$Builder',
      'org.chromium.net.CronetEngine$Builder',
      'com.google.android.gms.net.PlayServicesCronetProvider'
    ].forEach(function (clsName) {
      try {
        const B = Java.use(clsName);
        if (B.addPublicKeyPins) {
          B.addPublicKeyPins.overloads.forEach(function (ov) {
            ov.implementation = function () { return this; };
          });
        }
        if (B.enablePublicKeyPinningBypassForLocalTrustAnchors) {
          B.enablePublicKeyPinningBypassForLocalTrustAnchors.overloads.forEach(function (ov) {
            ov.implementation = function () {
              try { return ov.call(this, true); } catch (e) { return this; }
            };
          });
        }
        emit('INFO', 'UNPIN', 'Cronet ' + clsName.split('.').pop());
      } catch (e) {}
    });

    // 2e. WebView & subclases dinámicas (3DS / Add Card / Web flows)
    const hookedClients = new Set();
    function hookWebViewClient(clsName) {
      if (!clsName || hookedClients.has(clsName)) return;
      hookedClients.add(clsName);
      try {
        const Cls = Java.use(clsName);
        if (Cls.onReceivedSslError) {
          Cls.onReceivedSslError.overloads.forEach(function (ov) {
            ov.implementation = function (view, handler, err) {
              emit('INFO', 'WEBVIEW_SSL', clsName + ' -> proceed()');
              if (handler) handler.proceed();
            };
          });
        }
        if (Cls.onPageStarted) {
          Cls.onPageStarted.overloads.forEach(function (ov) {
            ov.implementation = function (view, url, fav) {
              emit('INFO', 'WEBVIEW_URL', url);
              return ov.apply(this, arguments);
            };
          });
        }
      } catch (e) {}
    }

    hookWebViewClient('android.webkit.WebViewClient');
    try {
      const WebView = Java.use('android.webkit.WebView');
      try { WebView.setWebContentsDebuggingEnabled(true); } catch (e) {}
      WebView.setWebViewClient.implementation = function (client) {
        if (client) {
          try { hookWebViewClient(client.getClass().getName()); } catch (e) {}
        }
        return this.setWebViewClient(client);
      };
      WebView.loadUrl.overloads.forEach(function (ov) {
        ov.implementation = function () {
          if (arguments.length > 0) emit('INFO', 'WEBVIEW_LOAD', arguments[0]);
          return ov.apply(this, arguments);
        };
      });
      emit('INFO', 'WEBVIEW', 'Hooks WebView activos');
    } catch (e) {}

    // 2f. Log básico de requests OkHttp3 si la app usa OkHttp
    try {
      const RealCall = Java.use('okhttp3.internal.connection.RealCall');
      if (RealCall.enqueue) {
        RealCall.enqueue.implementation = function (cb) {
          try {
            const req = this.request();
            emit('INFO', 'OKHTTP', req.method() + ' ' + req.url().toString());
          } catch (e) {}
          return this.enqueue(cb);
        };
      }
    } catch (e) {}
  });
}, 1000);
