'use strict';
/*
 * Script SSL Pinning + WebView 3DS/AddCard Fix + Cronet Unpin para: io.esim
 * Generado por LZLDROID (by Alexis LzL).
 * Se carga automáticamente al ejecutar [F] / frida-app sobre io.esim.
 */

setTimeout(function () {
  if (!Java.available) return;
  Java.perform(function () {
    const info = function (title, body) {
      try { send({ kind: 'INFO', title: title, body: String(body) }); } catch (e) {}
    };

    // 1. Conscrypt / NetworkSecurityConfig / SSLContext Unpinning
    try {
      const TrustManagerImpl = Java.use('com.android.org.conscrypt.TrustManagerImpl');
      TrustManagerImpl.verifyChain.implementation = function (untrustedChain) {
        return untrustedChain;
      };
      info('UNPIN', 'TrustManagerImpl.verifyChain');
    } catch (e) {}

    try {
      const NSTM = Java.use('android.security.net.config.NetworkSecurityTrustManager');
      NSTM.checkServerTrusted.overloads.forEach(function (ov) {
        ov.implementation = function () { return Java.use('java.util.ArrayList').$new(); };
      });
      info('UNPIN', 'NetworkSecurityTrustManager');
    } catch (e) {}

    // 2. OkHttp3 CertificatePinner
    try {
      const Pinner = Java.use('okhttp3.CertificatePinner');
      Pinner.check.overload('java.lang.String', 'java.util.List').implementation = function () {};
      if (Pinner['check$okhttp']) {
        Pinner['check$okhttp'].overloads.forEach(function (ov) {
          ov.implementation = function () {};
        });
      }
      info('UNPIN', 'okhttp3.CertificatePinner');
    } catch (e) {}

    // 3. Cronet (Android Connectivity / Chromium) - bypass local trust anchor pinning
    [
      'android.net.connectivity.org.chromium.net.ExperimentalCronetEngine$Builder',
      'android.net.connectivity.org.chromium.net.CronetEngine$Builder',
      'org.chromium.net.ExperimentalCronetEngine$Builder',
      'org.chromium.net.CronetEngine$Builder'
    ].forEach(function (clsName) {
      try {
        const B = Java.use(clsName);
        if (B.addPublicKeyPins) {
          B.addPublicKeyPins.overloads.forEach(function (ov) {
            ov.implementation = function () { return this; };
          });
        }
        if (B.enablePublicKeyPinningBypassForLocalTrustAnchors) {
          B.enablePublicKeyPinningBypassForLocalTrustAnchors.implementation = function () {
            return ovCallTrue(this, B.enablePublicKeyPinningBypassForLocalTrustAnchors);
          };
        }
        info('UNPIN', 'Cronet ' + clsName.split('.').pop());
      } catch (e) {}
    });

    function ovCallTrue(self, method) {
      try { return method.call(self, true); } catch (e) { return self; }
    }

    // 4. WebView Fix para Add Card / 3DS (SaveCard3DWebActivity & Payment3DWebActivity)
    const hookedClients = new Set();
    function hookWebViewClientSubclass(clsName) {
      if (!clsName || hookedClients.has(clsName)) return;
      hookedClients.add(clsName);
      try {
        const Cls = Java.use(clsName);
        if (Cls.onReceivedSslError) {
          Cls.onReceivedSslError.overloads.forEach(function (ov) {
            ov.implementation = function (view, handler, err) {
              try {
                info('WEBVIEW_SSL', clsName + ' -> handler.proceed() err=' + (err ? err.getPrimaryError() : '?'));
                if (handler) handler.proceed();
              } catch (e) {}
            };
          });
        }
        if (Cls.onReceivedError) {
          Cls.onReceivedError.overloads.forEach(function (ov) {
            ov.implementation = function () {
              try {
                const args = Array.prototype.slice.call(arguments);
                info('WEBVIEW_ERR', clsName + ' args=' + args.map(function (a) { return String(a); }).join(' | '));
              } catch (e) {}
              return ov.apply(this, arguments);
            };
          });
        }
        if (Cls.onPageStarted) {
          Cls.onPageStarted.overloads.forEach(function (ov) {
            ov.implementation = function (view, url, fav) {
              info('WEBVIEW_URL', String(url));
              return ov.apply(this, arguments);
            };
          });
        }
        info('WEBVIEW', 'Hooked client: ' + clsName);
      } catch (e) {}
    }

    hookWebViewClientSubclass('android.webkit.WebViewClient');
    hookWebViewClientSubclass('androidx.webkit.WebViewClientCompat');

    try {
      const WebView = Java.use('android.webkit.WebView');
      try { WebView.setWebContentsDebuggingEnabled(true); } catch (e) {}

      WebView.setWebViewClient.implementation = function (client) {
        try {
          if (client) hookWebViewClientSubclass(client.getClass().getName());
        } catch (e) {}
        return this.setWebViewClient(client);
      };

      WebView.loadUrl.overloads.forEach(function (ov) {
        ov.implementation = function () {
          try {
            if (arguments.length > 0) info('WEBVIEW_LOAD', String(arguments[0]));
          } catch (e) {}
          return ov.apply(this, arguments);
        };
      });

      WebView.postUrl.implementation = function (url, data) {
        info('WEBVIEW_POST', String(url));
        return this.postUrl(url, data);
      };
      info('WEBVIEW', 'WebView hooks activos (AddCard/3DS)');
    } catch (e) {}

    // 5. Log de Payloads JSON (kotlinx.serialization)
    const seen = new Set();
    function trySendJson(tag, val) {
      if (typeof val !== 'string' || val.length < 10) return;
      const t = val.trim();
      if (t[0] !== '{' && t[0] !== '[') return;
      const k = tag + ':' + t.slice(0, 64);
      if (seen.has(k)) return;
      if (seen.size > 400) seen.clear();
      seen.add(k);
      send({ kind: 'CIPHER', title: tag, body: t });
    }

    try {
      const KJson = Java.use('kotlinx.serialization.json.Json');
      if (KJson.decodeFromString) {
        KJson.decodeFromString.overloads.forEach(function (ov) {
          ov.implementation = function () {
            if (arguments.length >= 2) trySendJson('KJson.decode', arguments[1]);
            return ov.apply(this, arguments);
          };
        });
      }
      if (KJson.encodeToString) {
        KJson.encodeToString.overloads.forEach(function (ov) {
          ov.implementation = function () {
            const ret = ov.apply(this, arguments);
            trySendJson('KJson.encode', ret);
            return ret;
          };
        });
      }
      info('SCRIPT', 'Hook kotlinx.serialization.json.Json activo');
    } catch (e) {}
  });
}, 800);
