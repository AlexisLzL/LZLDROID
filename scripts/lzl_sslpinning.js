'use strict';
/*
 * lzl_sslpinning.js — Módulo global de SSL Unpinning (Java + Nativo BoringSSL/Cronet)
 * LZLDROID Suite • by Alexis LzL
 */

(function () {
  if (globalThis.__LZL_UNPIN_LOADED__) return;
  globalThis.__LZL_UNPIN_LOADED__ = true;

  const hookedNative = new Set();

  function logUnpin(msg) {
    try {
      send({ kind: 'INFO', title: 'LZL_UNPIN', body: msg });
    } catch (e) {
      console.log('[LZL_UNPIN] ' + msg);
    }
  }

  // 1. Capa Nativa: OpenSSL / BoringSSL / Cronet / WebView
  function hookNativeSslInModule(mod) {
    const lname = mod.name.toLowerCase();
    if (
      lname.indexOf('ssl') === -1 &&
      lname.indexOf('conscrypt') === -1 &&
      lname.indexOf('cronet') === -1 &&
      lname.indexOf('monochrome') === -1 &&
      lname.indexOf('webview') === -1 &&
      lname.indexOf('curl') === -1
    ) {
      return;
    }

    ['SSL_CTX_set_verify', 'SSL_set_verify'].forEach(function (sym) {
      try {
        const addr = Module.findExportByName(mod.name, sym);
        if (!addr || hookedNative.has(sym + ':' + addr)) return;
        hookedNative.add(sym + ':' + addr);
        Interceptor.attach(addr, {
          onEnter: function (args) {
            args[1] = ptr(0); // SSL_VERIFY_NONE
            args[2] = ptr(0);
          }
        });
        logUnpin(sym + ' -> ' + mod.name);
      } catch (e) {}
    });

    ['SSL_CTX_set_custom_verify', 'SSL_set_custom_verify'].forEach(function (sym) {
      try {
        const addr = Module.findExportByName(mod.name, sym);
        if (!addr || hookedNative.has(sym + ':' + addr)) return;
        hookedNative.add(sym + ':' + addr);
        const okCb = new NativeCallback(function () { return 0; }, 'int', ['pointer', 'pointer']);
        Interceptor.attach(addr, {
          onEnter: function (args) {
            args[1] = ptr(0);
            args[2] = okCb;
          }
        });
        logUnpin(sym + ' -> ' + mod.name);
      } catch (e) {}
    });

    try {
      const vr = Module.findExportByName(mod.name, 'SSL_get_verify_result');
      if (vr && !hookedNative.has('vr:' + vr)) {
        hookedNative.add('vr:' + vr);
        Interceptor.attach(vr, { onLeave: function (ret) { ret.replace(ptr(0)); } });
      }
    } catch (e) {}

    try {
      const x509v = Module.findExportByName(mod.name, 'X509_verify_cert');
      if (x509v && !hookedNative.has('x509v:' + x509v)) {
        hookedNative.add('x509v:' + x509v);
        Interceptor.attach(x509v, { onLeave: function (ret) { ret.replace(ptr(1)); } });
      }
    } catch (e) {}
  }

  function scanNativeUnpin() {
    const mods = Process.enumerateModules();
    for (let i = 0; i < mods.length; i++) {
      hookNativeSslInModule(mods[i]);
    }
  }

  scanNativeUnpin();
  setInterval(scanNativeUnpin, 4000);

  // 2. Capa Java / Kotlin / Android SDKs (diferido para no bloquear --spawn)
  setTimeout(function () {
    if (!Java.available) return;
    Java.perform(function () {
      const loaded = [];

      // TrustManager permisivo + SSLContext.init
      try {
        const X509TM = Java.use('javax.net.ssl.X509TrustManager');
        const SSLContext = Java.use('javax.net.ssl.SSLContext');
        const TrustAll = Java.registerClass({
          name: 'com.lzl.droid.TrustAllManager_' + Math.floor(Math.random() * 100000),
          implements: [X509TM],
          methods: {
            checkClientTrusted: function () {},
            checkServerTrusted: function () {},
            getAcceptedIssuers: function () { return []; }
          }
        });
        const tmArr = [TrustAll.$new()];
        SSLContext.init.overloads.forEach(function (ov) {
          ov.implementation = function (km, tm, sr) {
            return ov.call(this, km, tmArr, sr);
          };
        });
        loaded.push('SSLContext.init');
      } catch (e) {}

      // HostnameVerifier global en HttpsURLConnection
      try {
        const HV = Java.use('javax.net.ssl.HostnameVerifier');
        const AllowAllHV = Java.registerClass({
          name: 'com.lzl.droid.AllowAllHV_' + Math.floor(Math.random() * 100000),
          implements: [HV],
          methods: {
            verify: function () { return true; }
          }
        });
        const hvInst = AllowAllHV.$new();
        const HttpsURLConn = Java.use('javax.net.ssl.HttpsURLConnection');
        HttpsURLConn.setDefaultHostnameVerifier.implementation = function () {
          return this.setDefaultHostnameVerifier(hvInst);
        };
        HttpsURLConn.setHostnameVerifier.implementation = function () {
          return this.setHostnameVerifier(hvInst);
        };
        loaded.push('HttpsURLConnection');
      } catch (e) {}

      // Conscrypt TrustManagerImpl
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
        loaded.push('Conscrypt.TrustManagerImpl');
      } catch (e) {}

      // Android NetworkSecurityTrustManager
      try {
        const NSTM = Java.use('android.security.net.config.NetworkSecurityTrustManager');
        if (NSTM.checkPins) {
          NSTM.checkPins.implementation = function () {};
        }
        loaded.push('NetworkSecurityTrustManager');
      } catch (e) {}

      // OkHttp3 CertificatePinner + OkHostnameVerifier
      try {
        const Pinner3 = Java.use('okhttp3.CertificatePinner');
        Pinner3.check.overloads.forEach(function (ov) {
          ov.implementation = function () {};
        });
        if (Pinner3['check$okhttp']) {
          Pinner3['check$okhttp'].overloads.forEach(function (ov) {
            ov.implementation = function () {};
          });
        }
        loaded.push('OkHttp3.CertificatePinner');
      } catch (e) {}

      try {
        const OkHV = Java.use('okhttp3.internal.tls.OkHostnameVerifier');
        OkHV.verify.overloads.forEach(function (ov) {
          ov.implementation = function () { return true; };
        });
        loaded.push('OkHostnameVerifier');
      } catch (e) {}

      // OkHttp2 legacy
      try {
        const Pinner2 = Java.use('com.squareup.okhttp.CertificatePinner');
        Pinner2.check.overloads.forEach(function (ov) {
          ov.implementation = function () {};
        });
        loaded.push('OkHttp2.CertificatePinner');
      } catch (e) {}

      // WebViewClient SSL errors
      try {
        const WVC = Java.use('android.webkit.WebViewClient');
        WVC.onReceivedSslError.implementation = function (view, handler, err) {
          handler.proceed();
        };
        loaded.push('WebViewClient');
      } catch (e) {}

      // TrustKit
      try {
        const TK = Java.use('com.datatheorem.android.trustkit.pinning.OkHostnameVerifier');
        TK.verify.overloads.forEach(function (ov) {
          ov.implementation = function () { return true; };
        });
        loaded.push('TrustKit');
      } catch (e) {}

      if (loaded.length > 0) {
        logUnpin('Java activo (' + loaded.join(', ') + ')');
      }
    });
  }, 1200);
})();
