// Pure-JS RSA-2048 PKCS#1 v1.5 + MD5 signing for Cloudflare Workers (zero Node polyfills)
import { VOICE_CATALOG } from './voices.js';

const CAPCUT_API_ORIGIN = 'https://editor-api-sg.capcutapi.com';
const CAPCUT_APP_VERSION = '8.7.0';
const CAPCUT_APP_ID = '359289';
const CAPCUT_RSA_E = 65537n;
const CAPCUT_RSA_N = BigInt(
  '0x993777e0bc386fb22e95d49787fcd808c95af884dd186e53796cfa69df8ec927' +
  '78afe22b638e40a2aad8531850d9d97eef3fa2eebff9bc46bcaebdfd0587c1f0' +
  '018c40b99903c1e6829581b2aae7fd5e9d69400b90a9e42dbef4167df60898a0' +
  '22e197018ab151d1ae237e34682fb4bf912cde9b89b07cb37f4d7f01e944e027' +
  '5ce9b66142b01224b061f11dc1413a180a59835520d4424dbca3cb25fe0b8067' +
  '89f7d37563fba4a2bf51dac8f09d57a9295559cc0401b8fae9946f01a69f5df6' +
  '3777e0a732daac51775f25a64b5ce10ff274ee233facff060cef48b241cd1ddd' +
  'a986b3b41ba2b3adc1409d30478d5bfe8420447f337f9e8dc5340f40b82dfa9b'
);

const BABI_PARAM = {
  feature_entrance: 'editor',
  feature_entrance_detail: 'editor-feature-text_to_speech',
  feature_key: 'text_to_speech',
  scenario: 'video_editor',
};

const XML_LANG = { en: 'en-US', ko: 'ko-KR', ja: 'ja-JP', vi: 'vi-VN', zh: 'zh-CN' };
const enc = new TextEncoder();

// Compact pure-JS MD5 (RFC 1321) operating on UTF-8 bytes
function md5Hex(str) {
  const bytes = enc.encode(str);
  const len = bytes.length;
  const n = (((len + 8) >> 6) + 1) << 4;
  const m = new Int32Array(n);
  for (let i = 0; i < len; i++) m[i >> 2] |= bytes[i] << ((i & 3) << 3);
  m[len >> 2] |= 0x80 << ((len & 3) << 3);
  m[n - 2] = len << 3;
  m[n - 1] = len >>> 29;

  const S = [
    7,12,17,22,7,12,17,22,7,12,17,22,7,12,17,22,
    5,9,14,20,5,9,14,20,5,9,14,20,5,9,14,20,
    4,11,16,23,4,11,16,23,4,11,16,23,4,11,16,23,
    6,10,15,21,6,10,15,21,6,10,15,21,6,10,15,21,
  ];
  const K = new Int32Array(64);
  for (let i = 0; i < 64; i++) K[i] = Math.floor(Math.abs(Math.sin(i + 1)) * 4294967296) | 0;

  let a0 = 0x67452301, b0 = 0xefcdab89 | 0, c0 = 0x98badcfe | 0, d0 = 0x10325476;
  for (let off = 0; off < n; off += 16) {
    let a = a0, b = b0, c = c0, d = d0;
    for (let i = 0; i < 64; i++) {
      let f, g;
      if (i < 16) { f = (b & c) | (~b & d); g = i; }
      else if (i < 32) { f = (d & b) | (~d & c); g = (5 * i + 1) & 15; }
      else if (i < 48) { f = b ^ c ^ d; g = (3 * i + 5) & 15; }
      else { f = c ^ (b | ~d); g = (7 * i) & 15; }
      const tmp = d; d = c; c = b;
      const x = (a + f + K[i] + m[off + g]) | 0;
      b = (b + ((x << S[i]) | (x >>> (32 - S[i])))) | 0;
      a = tmp;
    }
    a0 = (a0 + a) | 0; b0 = (b0 + b) | 0; c0 = (c0 + c) | 0; d0 = (d0 + d) | 0;
  }
  const hex = w => [0, 8, 16, 24].map(sh => ((w >>> sh) & 255).toString(16).padStart(2, '0')).join('');
  return hex(a0) + hex(b0) + hex(c0) + hex(d0);
}

function modPow(base, exp, mod) {
  let res = 1n, b = base % mod, e = exp;
  while (e > 0n) {
    if (e & 1n) res = (res * b) % mod;
    e >>= 1n;
    b = (b * b) % mod;
  }
  return res;
}

function rsaEncryptBase64(plainText) {
  const msg = enc.encode(plainText);
  const k = 256;
  const psLen = k - msg.length - 3;
  const em = new Uint8Array(k);
  em[0] = 0x00; em[1] = 0x02;
  let filled = 0;
  while (filled < psLen) {
    const rnd = new Uint8Array(psLen - filled + 16);
    crypto.getRandomValues(rnd);
    for (const byte of rnd) {
      if (byte !== 0) {
        em[2 + filled++] = byte;
        if (filled === psLen) break;
      }
    }
  }
  em[2 + psLen] = 0x00;
  em.set(msg, 3 + psLen);

  let mInt = 0n;
  for (const byte of em) mInt = (mInt << 8n) | BigInt(byte);
  let cInt = modPow(mInt, CAPCUT_RSA_E, CAPCUT_RSA_N);
  const out = new Uint8Array(k);
  for (let i = k - 1; i >= 0; i--) {
    out[i] = Number(cInt & 0xffn);
    cInt >>= 8n;
  }
  let bin = '';
  for (let i = 0; i < out.length; i++) bin += String.fromCharCode(out[i]);
  return btoa(bin);
}

function makeDeviceId() {
  const arr = new Uint8Array(18);
  crypto.getRandomValues(arr);
  return '7' + [...arr].map(x => x % 10).join('');
}

function escapeSsml(s) {
  return String(s || '')
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&apos;');
}

function findAudioUrl(node) {
  if (!node || typeof node !== 'object') return null;
  for (const [k, v] of Object.entries(node)) {
    if (typeof v === 'string' && /^(audio_url|audio_url_v2|download_url|voice_url|speech_url)$/.test(k)) return v;
  }
  for (const v of Object.values(node)) {
    let cur = v;
    if (typeof v === 'string' && (v[0] === '{' || v[0] === '[')) {
      try { cur = JSON.parse(v); } catch { /* ignore */ }
    }
    const hit = findAudioUrl(cur);
    if (hit) return hit;
  }
  return null;
}

export function resolveCloudVoice(voiceId, lang = '') {
  const raw = String(voiceId || '').trim();
  const voices = VOICE_CATALOG.voices;
  let targetLang = String(lang || '').toLowerCase().slice(0, 2);
  if (raw.startsWith('auto_11labs:')) {
    targetLang = raw.split(':')[1].slice(0, 2);
    return voices.find(v => v.language === targetLang && v.recommended) || voices.find(v => v.language === targetLang) || voices[0];
  }
  const hit = voices.find(v => v.id === raw) || voices.find(v => targetLang && v.language === targetLang && v.providerVoiceId === raw) || voices.find(v => v.providerVoiceId === raw);
  if (hit) return hit;
  if (targetLang) return voices.find(v => v.language === targetLang && v.recommended) || voices.find(v => v.language === targetLang) || voices[0];
  return voices[0];
}

function signedHeaders(apiPath, bodyStr, deviceId, deviceTime) {
  const trace = crypto.randomUUID().replaceAll('-', '');
  return {
    'content-type': 'application/json',
    appvr: CAPCUT_APP_VERSION,
    ch: 'capcutpc_google',
    'device-time': deviceTime,
    lan: 'vi-VN',
    loc: 'VN',
    pf: '3',
    'sign-ver': '1',
    tdid: deviceId,
    'x-ss-stub': md5Hex(bodyStr),
    'x-ss-dp': CAPCUT_APP_ID,
    'x-khronos': deviceTime,
    'user-agent': 'Cronet/TTNetVersion:1d7cc3b1 2025-07-16 QuicVersion:52c2b40d 2025-04-03',
    'store-country-code': 'vn',
    'store-country-code-src': 'did',
    'is-dispatch-us-ttp': '0',
    'is-app-region-us-ttp': '0',
    'app-sdk-version': CAPCUT_APP_VERSION,
    appid: CAPCUT_APP_ID,
    sign: md5Hex(`9e2c|${apiPath.slice(-7)}|3|${CAPCUT_APP_VERSION}|${deviceTime}|${deviceId}|11ac`),
    'x-tt-trace-id': `00-${trace}-${trace.slice(0, 16)}-01`,
  };
}

export async function previewCloudTts(env, { voice, text, lang, rate = 1.0 }) {
  const v = resolveCloudVoice(voice, lang);
  const langMeta = VOICE_CATALOG.languages.find(l => l.id === v.language) || VOICE_CATALOG.languages[1];
  const cleanText = String(text || '').trim().slice(0, 260) || langMeta.sampleText;

  // Optional direct ElevenLabs REST API
  if (env.ELEVENLABS_API_KEY && v.platform === '11labs') {
    const er = await fetch(`https://api.elevenlabs.io/v1/text-to-speech/${v.providerVoiceId}`, {
      method: 'POST',
      headers: {
        'xi-api-key': env.ELEVENLABS_API_KEY,
        'content-type': 'application/json',
        accept: 'audio/mpeg',
      },
      body: JSON.stringify({
        text: cleanText,
        model_id: 'eleven_multilingual_v2',
        voice_settings: { stability: 0.45, similarity_boost: 0.78 },
      }),
    });
    if (er.ok) return { bytes: await er.arrayBuffer(), voice: v };
  }

  const deviceId = makeDeviceId();
  const installId = makeDeviceId();
  const xmlLang = XML_LANG[v.language] || 'en-US';
  const rVal = Number(rate) || 1;
  const rateStr = Number.isInteger(rVal) ? `${rVal}.0` : String(rVal);
  const reqKey = `${v.platform}_text_to_speech`;

  const ssml = `<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="${xmlLang}">
    <voice name="${v.providerVoiceId}" mock_tone_info="" platform="${v.platform}" resource_id="${v.resourceId}" emotion="" emotion_scale="0" style="" role="" moyin_emotion="" is_clone_tone="false" need_subtitle_timestamp="false">
        <prosody rate="${rateStr}">${escapeSsml(cleanText)}</prosody>
    </voice>
</speak>`;
  const extraInfo = JSON.stringify({ benefit_info: {} });
  const payload = {
    audio_format: 'mp3',
    babi_param: JSON.stringify(BABI_PARAM),
    credit_disable: false,
    extra_info: extraInfo,
    need_merge_voice: false,
    need_subtitle_timestamp: false,
    scene: 'text_to_speech',
    ssml,
    sign: rsaEncryptBase64(`appid:${CAPCUT_APP_ID}&did:${deviceId}&creditDisable:false&ssml:${md5Hex(ssml)}&extraInfo:${extraInfo}`),
  };

  const deviceTime = String(Math.floor(Date.now() / 1000));
  const createBody = JSON.stringify({
    bind_id: crypto.randomUUID(),
    can_queue: true,
    enter_from: 'text_to_speech',
    tasks: [{ context: crypto.randomUUID(), payload: JSON.stringify(payload), req_key: reqKey, task_version: 'v3' }],
  });
  const q1 = new URLSearchParams({
    app_name: 'CapCut', device_type: 'Windows', os_version: '10.0.22631', channel: 'capcutpc_google',
    version_name: CAPCUT_APP_VERSION, device_brand: 'Windows', device_id: deviceId, iid: installId,
    version_code: CAPCUT_APP_VERSION, device_platform: 'windows', aid: CAPCUT_APP_ID,
    region: 'VN', babi_param: JSON.stringify(BABI_PARAM),
  });
  const cr = await fetch(`${CAPCUT_API_ORIGIN}/lv/v1/common_task/new?${q1}`, {
    method: 'POST', body: createBody, headers: signedHeaders('/lv/v1/common_task/new', createBody, deviceId, deviceTime),
  });
  const cd = await cr.json().catch(() => ({}));
  const t0 = cd?.data?.tasks?.[0];
  if (!cr.ok || (cd.ret && String(cd.ret) !== '0' && String(cd.ret) !== '200') || !t0) {
    throw new Error('Không tạo được bản nghe thử TTS (' + (cd.errmsg || cd.ret || cr.status) + ').');
  }
  const directUrl = findAudioUrl(t0);
  if (directUrl) {
    const ar = await fetch(directUrl);
    return { bytes: await ar.arrayBuffer(), voice: v };
  }

  for (let i = 0; i < 20; i++) {
    await new Promise(r => setTimeout(r, 900));
    const qt = String(Math.floor(Date.now() / 1000));
    const qb = JSON.stringify({ tasks: [{ bind_id: '', id: t0.id, req_key: reqKey, task_version: 'v3', token: t0.token }] });
    const q2 = new URLSearchParams({
      app_name: 'CapCut', device_type: 'Windows', os_version: '10.0.22631', channel: 'capcutpc_google',
      version_name: CAPCUT_APP_VERSION, device_brand: 'Windows', device_id: deviceId, iid: installId,
      version_code: CAPCUT_APP_VERSION, device_platform: 'windows', aid: CAPCUT_APP_ID,
    });
    const qr = await fetch(`${CAPCUT_API_ORIGIN}/lv/v1/common_task/query?${q2}`, {
      method: 'POST', body: qb, headers: signedHeaders('/lv/v1/common_task/query', qb, deviceId, qt),
    });
    const qd = await qr.json().catch(() => ({}));
    const task = qd?.data?.tasks?.[0];
    const url = findAudioUrl(task);
    if (url) {
      const ar = await fetch(url);
      if (!ar.ok) throw new Error('Tải âm thanh nghe thử lỗi: ' + ar.status);
      return { bytes: await ar.arrayBuffer(), voice: v };
    }
    const st = String(task?.status || '').toLowerCase();
    if (st === 'failed' || st === 'error' || st === '3' || st === 'fail') {
      throw new Error('Máy chủ giọng đọc trả lỗi.');
    }
  }
  throw new Error('Hết thời gian chờ nghe thử giọng.');
}
