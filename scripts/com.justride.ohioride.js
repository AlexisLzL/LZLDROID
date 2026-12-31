'use strict';
/*
 * Script SSL Pinning + Descifrado Masabi/JustRideSDK para: com.justride.ohioride
 * Generado por LZLDROID (by Alexis LzL).
 */

setTimeout(function () {
  if (!Java.available) return;
  Java.perform(function () {
    // 1. SSL Unpinning
    try {
      const TrustManagerImpl = Java.use('com.android.org.conscrypt.TrustManagerImpl');
      TrustManagerImpl.verifyChain.implementation = function (untrustedChain) {
        return untrustedChain;
      };
    } catch (e) {}

    try {
      const Pinner = Java.use('okhttp3.CertificatePinner');
      Pinner.check.overload('java.lang.String', 'java.util.List').implementation = function () {};
      Pinner['check$okhttp'].implementation = function () {};
    } catch (e) {}

    try {
      const WVC = Java.use('android.webkit.WebViewClient');
      WVC.onReceivedSslError.implementation = function (view, handler, err) {
        handler.proceed();
      };
    } catch (e) {}

    // 2. Hook directo a Masabi / JustRideSDK Crypto
    const JString = Java.use('java.lang.String');
    const seen = new Set();

    function tryDecodeAndSend(tag, val) {
      if (!val) return;
      let text = null;
      try {
        if (typeof val === 'string') {
          text = val;
        } else if (val.$className === '[B' || (val.length !== undefined && typeof val[0] === 'number')) {
          text = JString.$new(val, 'UTF-8').toString();
        }
      } catch (e) {}
      if (!text || text.length < 10) return;
      const t = text.trim();
      if (t[0] !== '{' && t[0] !== '[') return;
      try { JSON.parse(t); } catch (e) { return; }
      const key = tag + ':' + t.slice(0, 80);
      if (seen.has(key)) return;
      if (seen.size > 500) seen.clear();
      seen.add(key);
      send({ kind: 'CIPHER', title: tag, body: t });
    }

    const targetClasses = [
      'com.masabi.justride.sdk.helpers.SDKEncryptionManager',
      'com.justride.platform.crypto.EncryptionHelper',
      'com.justride.platform.crypto.EncryptionManager',
      'com.masabi.justride.sdk.crypto.AESBytesEncryptor',
      'com.masabi.justride.sdk.crypto.AESBytesDecryptor',
      'com.masabi.encryptme.EncryptME',
      'com.masabi.encryptme.EncryptMERSA',
      'com.masabi.encryptme.EncryptMEWrapper',
      'com.masabi.crypto.EncryptionManager'
    ];

    // 3. Hook kotlinx.serialization.json.Json (captura el JSON antes de cifrar/comprimir y después de descifrar)
    try {
      const KJson = Java.use('kotlinx.serialization.json.Json');
      if (KJson.decodeFromString) {
        KJson.decodeFromString.overloads.forEach(function (ov) {
          ov.implementation = function () {
            if (arguments.length >= 2 && typeof arguments[1] === 'string') {
              tryDecodeAndSend('KJson.decode:IN', arguments[1]);
            }
            return ov.apply(this, arguments);
          };
        });
      }
      if (KJson.encodeToString) {
        KJson.encodeToString.overloads.forEach(function (ov) {
          ov.implementation = function () {
            const ret = ov.apply(this, arguments);
            if (typeof ret === 'string') {
              tryDecodeAndSend('KJson.encode:OUT', ret);
            }
            return ret;
          };
        });
      }
      send({ kind: 'INFO', title: 'SCRIPT', body: 'Hook kotlinx.serialization.json.Json activo' });
    } catch (e) {}

    targetClasses.forEach(function (clsName) {
      try {
        const cls = Java.use(clsName);
        const shortName = clsName.split('.').pop();
        const methods = cls.class.getDeclaredMethods();
        const hookedNames = new Set();
        for (let i = 0; i < methods.length; i++) {
          const mName = methods[i].getName();
          if (hookedNames.has(mName)) continue;
          hookedNames.add(mName);
          if (!cls[mName] || !cls[mName].overloads) continue;
          cls[mName].overloads.forEach(function (ov) {
            ov.implementation = function () {
              for (let a = 0; a < arguments.length; a++) {
                tryDecodeAndSend(shortName + '.' + mName + ':IN', arguments[a]);
              }
              const ret = ov.apply(this, arguments);
              tryDecodeAndSend(shortName + '.' + mName + ':OUT', ret);
              return ret;
            };
          });
        }
        send({ kind: 'INFO', title: 'SCRIPT', body: 'Hook Masabi crypto: ' + shortName });
      } catch (e) {}
    });
  });
}, 1500);
