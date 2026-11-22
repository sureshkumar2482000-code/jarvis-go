/* Jarvis Go shim: the Jarvis page as a stand-alone phone web app. No Claude, no laptop:
   brain = Groq called directly from the phone with the owner's own key (kept only in this phone's browser). */
(function () {
  'use strict';
  if (window.claude) return;                       // running on claude.ai: keep the real capabilities
  const MODELS = ['openai/gpt-oss-120b', 'qwen/qwen3.8-27b', 'openai/gpt-oss-20b'];
  const key = () => { try { return JSON.parse(localStorage.getItem('jv_groq_key') || '""'); } catch (e) { return ''; } };
  const est = m => Math.round(JSON.stringify(m).length / 2.2) + 50;
  const squeeze = (t, keep) => { t = String(t || ''); if (t.length <= keep) return t; const h = Math.round(keep * .65); return t.slice(0, h) + '\n…[சுருக்கப்பட்டது]…\n' + t.slice(-(keep - h)); };
  function fit(msgs, budget) {
    msgs = msgs.map(m => Object.assign({}, m));
    for (const cap of [6000, 3500, 2000, 1200, 700]) { if (est(msgs) <= budget) break; for (const m of msgs) if (m.role === 'tool' || (m.role === 'assistant' && m.content)) m.content = squeeze(m.content, cap); }
    const i = msgs.findIndex(m => m.role === 'user'); let keep = 14000; const orig = i >= 0 ? msgs[i].content : '';
    while (i >= 0 && est(msgs) > budget && keep > 1500) { msgs[i].content = squeeze(orig, keep); keep = Math.round(keep * .7); }
    return msgs;
  }
  async function groq(messages, tools) {
    const k = key(); if (!k) return { error: 'Groq key இல்லை — Settings-ல் உங்கள் Groq key-ஐ ஒருமுறை சேமியுங்கள்.' };
    let small = fit(messages, 7600 - 2000 - (tools ? 1200 : 0)), wait = null, last = '';
    for (const model of MODELS) {
      const body = { model, messages: small, max_tokens: 2000, temperature: 0.3 }; if (tools) { body.tools = tools; body.tool_choice = 'auto'; }
      let r; try { r = await fetch('https://api.groq.com/openai/v1/chat/completions', { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + k }, body: JSON.stringify(body) }); }
      catch (e) { return { error: 'இணையம் இல்லை / Groq அணுக முடியவில்லை' }; }
      const txt = await r.text(); last = model + ' ' + r.status + ': ' + txt.slice(0, 140);
      if (r.ok) { const d = JSON.parse(txt), m = d.choices[0].message || {}; m.content = String(m.content || '').replace(/<think>[\s\S]*?<\/think>/g, '').trim(); return { message: m, brain: 'Groq ' + model }; }
      if (r.status === 401 || r.status === 403) return { error: 'Groq key தவறு — Settings-ல் சரியான key போடுங்கள்.' };
      if (r.status === 413 || /too large/i.test(txt)) { small = fit(small, Math.round(est(small) * .6)); continue; }
      if (r.status === 429) { const m = txt.match(/try again in ([\d.]+)(ms|s|m)/); if (m) { const v = +m[1] * (m[2] === 'ms' ? .001 : m[2] === 'm' ? 60 : 1); if (v <= 90) wait = wait == null ? v : Math.min(wait, v); } continue; }
    }
    if (wait != null) return { wait: Math.ceil(wait) + 1 };
    return { error: 'Groq இன்றைய இலவச வரம்பு முடிந்தது (' + last + '). நாளை மீண்டும், அல்லது laptop Jarvis Desk-ஐப் பயன்படுத்துங்கள்.' };
  }
  const api = async (path, body) => groq(body.messages, body.tools);
  const sleep = (ms, signal) => new Promise((res, rej) => {
    const t = setTimeout(res, ms);
    if (signal) signal.addEventListener('abort', () => { clearTimeout(t); rej({ code: 'aborted', message: 'நிறுத்தப்பட்டது' }); }, { once: true });
  });
  const b64 = blob => new Promise(res => { const f = new FileReader(); f.onload = () => res(String(f.result).split(',')[1]); f.readAsDataURL(blob); });
  const lang = () => { try { return JSON.parse(localStorage.getItem('jv_lang') || '"ta"') === 'en' ? 'en-IN' : 'ta-IN'; } catch (e) { return 'ta-IN'; } };

  /* ---------- sample: tool-calling loop against /api/desk/chat ---------- */
  async function sample(input, opts) {
    opts = opts || {};
    const msgs = typeof input === 'string' ? [{ role: 'user', content: input }] : input.map(m => ({ role: m.role, content: String(m.content) }));
    const tools = (opts.tools || []).map(t => ({ type: 'function', function: { name: t.name, description: t.description || '', parameters: t.inputSchema || { type: 'object', properties: {} } } }));
    let images = null;
    for (let round = 0; round < 40; round++) {
      if (opts.signal && opts.signal.aborted) throw { code: 'aborted', message: 'நிறுத்தப்பட்டது' };
      const r = await api('', { messages: msgs, tools: tools.length ? tools : undefined });
      images = null;
      if (r.wait) {                                  // Groq per-minute limit: wait and continue (no tokens lost)
        if (opts.onText) opts.onText({ text: '⏳ மூளை ஓய்வு ' + r.wait + ' வினாடி… பிறகு தானாகத் தொடரும்', delta: '' });
        await sleep(r.wait * 1000, opts.signal); round--; continue;
      }
      if (r.error) throw { code: 'unavailable', message: r.error };
      window.__deskBrain = r.brain;
      const m = r.message || {};
      if (m.tool_calls && m.tool_calls.length && tools.length) {
        msgs.push({ role: 'assistant', content: m.content || '', tool_calls: m.tool_calls });
        for (const c of m.tool_calls) {
          const tool = (opts.tools || []).find(t => t.name === (c.function && c.function.name));
          let out;
          try { out = tool ? await tool.execute(JSON.parse((c.function && c.function.arguments) || '{}')) : 'unknown tool'; }
          catch (e) { out = 'error: ' + (e && e.message || e); }
          msgs.push({ role: 'tool', tool_call_id: c.id, content: String(out).slice(0, 5000) });
        }
        if (opts.onText) opts.onText({ text: '🛠 கருவிகள் வேலை செய்கின்றன… (' + (round + 1) + ')', delta: '' });
        continue;
      }
      const text = String(m.content || '');
      if (opts.onText) opts.onText({ text, delta: text });
      return { text, truncated: false, brain: r.brain };
    }
    return { text: 'கருவி அழைப்புகள் அதிகமானதால் நிறுத்தினேன் — "தொடர்" என்று சொல்லுங்கள்.', truncated: true };
  }
  sample.limits = async () => ({ images: false });
  sample.json = async (input, opts) => { const r = await sample(input, opts); return JSON.parse((r.text.match(/[\[{][\s\S]*[\]}]/) || ['null'])[0]); };

  /* ---------- dictation: browser speech recognition ---------- */
  function makeDictation() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return null;
    let rec = null, hp = () => {}, hf = () => {}, hs = () => {}, done = null;
    return {
      onPartial: f => { hp = f; }, onFinal: f => { hf = f; }, onState: f => { hs = f; },
      start() {
        return new Promise((res, rej) => {
          rec = new SR(); rec.lang = lang(); rec.interimResults = true; rec.continuous = false;
          rec.onstart = () => { hs({ state: 'listening' }); res(); };
          rec.onresult = e => { for (let i = e.resultIndex; i < e.results.length; i++) { const t = e.results[i][0].transcript; e.results[i].isFinal ? hf({ text: t }) : hp({ text: t }); } };
          rec.onerror = e => { if (e.error === 'not-allowed') rej({ code: 'not_granted' }); };
          rec.onend = () => { hs({ state: 'idle', reason: 'stopped' }); if (done) { done(); done = null; } };
          try { rec.start(); } catch (e) { rej({ code: 'dismissed' }); }
        });
      },
      stop() { return new Promise(r => { done = r; try { rec && rec.stop(); } catch (e) { r(); } }); }
    };
  }

  /* ---------- tts: browser voices ---------- */
  const tts = 'speechSynthesis' in window ? {
    speak(text, o) {
      return new Promise((res, rej) => {
        const u = new SpeechSynthesisUtterance(String(text).slice(0, 2000)); u.lang = (o && o.language === 'en') ? 'en-IN' : lang();
        const v = speechSynthesis.getVoices().find(v => v.lang && v.lang.toLowerCase().startsWith(u.lang.slice(0, 2))); if (v) u.voice = v;
        u.rate = (o && o.rate) || 1; u.onend = () => res(); u.onerror = () => rej({ code: 'unavailable' }); speechSynthesis.speak(u);
      });
    },
    stop() { speechSynthesis.cancel(); }, onState() {}
  } : null;

  /* ---------- downloads ---------- */
  const downloads = {
    async save({ filename, data }) {
      const blob = data instanceof Blob ? data : new Blob([data]);
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = filename;
      document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 4000);
    }
  };

  window.claude = {
    use: async name => {
      if (name === 'sample') return sample;
      if (name === 'dictation') return makeDictation();
      if (name === 'tts') return tts;
      if (name === 'downloads') return downloads;
      return null;
    }
  };
  window.IS_GO = true;
})();
