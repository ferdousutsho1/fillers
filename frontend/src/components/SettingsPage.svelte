<script lang="ts">
  import { api } from '../lib/api';
  import { app } from '../lib/app.svelte';
  import { editor } from '../lib/editor.svelte';
  import type { ActivateOn } from '../lib/panels';
  import type { FillerCategory } from '../lib/types';
  import { updates } from '../lib/updates.svelte';
  import Icon from './Icon.svelte';
  import ThemeToggle from './ThemeToggle.svelte';

  const c = app.config;
  let key = $state('');
  let padding = $state(c?.padding_ms ?? 30);
  let gapMs = $state(c?.gap_ms ?? 250);
  let xfadeMs = $state(c?.crossfade_ms ?? 20);
  let fps = $state(c?.default_fps ?? 25);
  let wpc = $state(c?.words_per_caption ?? 6);
  let maxChars = $state(c?.max_chars_per_line ?? 42);
  let model = $state(c?.elevenlabs_model_id ?? 'scribe_v3');
  let cats = $state<[string, FillerCategory][]>(Object.entries(c?.filler_categories ?? {}));
  let newWord = $state('');
  let saving = $state(false);

  async function setPaid(on: boolean) {
    try {
      app.config = await api.saveConfig({ paid_work: on } as never);
      if (app.project) app.canSharpen = false; // asked again when the project is next opened
    } catch (e) { app.error(e); }
  }

  async function setChecks(on: boolean) {
    try { app.config = await api.saveConfig({ check_updates: on } as never); } catch (e) { app.error(e); }
  }

  async function setAnimation(on: boolean) {
    try { app.config = await api.saveConfig({ startup_animation: on } as never); } catch (e) { app.error(e); }
  }

  async function save() {
    saving = true;
    try {
      const patch: Record<string, unknown> = {
        padding_ms: Math.max(0, Math.round(padding)),
        gap_ms: Math.max(1, Math.round(gapMs)), crossfade_ms: Math.max(5, Math.min(100, Math.round(xfadeMs))),
        default_fps: fps, words_per_caption: Math.max(1, Math.round(wpc)),
        max_chars_per_line: Math.max(10, Math.round(maxChars)), elevenlabs_model_id: model.trim() || 'scribe_v3',
        filler_categories: Object.fromEntries(cats),
      };
      if (key.trim()) patch.elevenlabs_api_key = key.trim();
      app.config = await api.saveConfig(patch as never);
      key = '';
      if (app.project) await app.refreshFillers();
      app.toast('Settings saved', 'success');
    } catch (e) { app.error(e); }
    saving = false;
  }

  async function clearKey() {
    if (!confirm('Remove the saved ElevenLabs API key from this PC?')) return;
    app.config = await api.saveConfig({ elevenlabs_api_key: '' } as never);
  }

  function addWord() {
    const w = newWord.trim().toLowerCase();
    if (!w || cats.some(([k]) => k === w)) return;
    const esc = w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    cats = [...cats, [w, { label: w, patterns: [w.includes(' ') ? w : `^${esc}$`], default_on: false }]];
    newWord = '';
  }
  function removeCat(k: string) { cats = cats.filter(([x]) => x !== k); }
  function toggleDefault(k: string) {
    cats = cats.map(([x, v]) => [x, x === k ? { ...v, default_on: !v.default_on } : v]);
  }
</script>

<div class="page">
  <header>
    <button class="btn ghost" onclick={() => app.back()}><Icon name="back" />Back</button>
    <ThemeToggle />
  </header>
  <main>
    <h1>Settings</h1>

    <section>
      <h2>ElevenLabs</h2>
      <p class="muted">Your key is stored only on this PC and sent only to ElevenLabs.</p>
      <div class="grid">
        <div>
          <label class="lbl" for="key">API key {#if c?.has_api_key || app.config?.has_api_key}<span class="ok">● saved</span>{/if}</label>
          <div class="row">
            <input id="key" class="field mono" type="password" autocomplete="off" placeholder={app.config?.has_api_key ? '•••••••• (enter a new key to replace)' : 'Paste your API key'} bind:value={key} />
            {#if app.config?.has_api_key}<button class="btn" onclick={clearKey}>Remove</button>{/if}
          </div>
        </div>
        <div>
          <label class="lbl" for="model">Model id</label>
          <input id="model" class="field mono" bind:value={model} />
        </div>
      </div>
    </section>

    <section>
      <h2>Offline transcription</h2>
      <p class="muted">Models, their folder, and finding ones you already have.</p>
      <label class="check"><input type="checkbox" checked={app.config?.paid_work} onchange={(e) => setPaid((e.target as HTMLInputElement).checked)} />
        <span>I use Fillers for paid work<small>Leaves out CrisperWhisper and sharper word timing, which are for non-commercial use only. Cuts will be a little less exact.</small></span></label>
      <button class="btn" onclick={() => app.go('models')}><Icon name="chip" size={14} />Models and folder</button>
    </section>

    <section>
      <h2>Editing</h2>
      <div class="grid three">
        <div>
          <label class="lbl" for="pad">Cut padding (ms)</label>
          <input id="pad" class="field mono" type="number" min="0" max="500" bind:value={padding} />
          <p class="hint">Kept next to each cut so words aren't clipped.</p>
        </div>
        <div>
          <label class="lbl" for="gapms">Gap length (ms)</label>
          <input id="gapms" class="field mono" type="number" min="1" bind:value={gapMs} />
          <p class="hint">Default for cuts set to “Gap”: a muted pause, never longer than what it replaces.</p>
        </div>
        <div>
          <label class="lbl" for="xfms">Crossfade length (ms)</label>
          <input id="xfms" class="field mono" type="number" min="5" max="100" bind:value={xfadeMs} />
          <p class="hint">Default for cuts set to “Crossfade”, 5–100 ms. Softens joins that sound harsh.</p>
        </div>
        <div>
          <label class="lbl" for="fps">Timeline frame rate for audio-only</label>
          <input id="fps" class="field mono" type="number" min="1" step="0.001" bind:value={fps} />
          <p class="hint">Video projects use the video's own rate.</p>
        </div>
        <div>
          <label class="lbl" for="theme">Theme</label>
          <select id="theme" class="field" value={app.themePref} onchange={(e) => app.setTheme((e.target as HTMLSelectElement).value as never)}>
            <option value="system">Follow Windows</option>
            <option value="dark">Black</option>
            <option value="light">White</option>
          </select>
        </div>
        <div>
          <label class="lbl" for="anim">Starting animation</label>
          <select id="anim" class="field" value={app.config?.startup_animation === false ? 'off' : 'on'}
            onchange={(e) => setAnimation((e.target as HTMLSelectElement).value === 'on')}>
            <option value="on">Play when the app opens</option>
            <option value="off">Off</option>
          </select>
          <p class="hint">Click anywhere during it to skip.</p>
        </div>
        <div>
          <label class="lbl" for="actv">Active panel</label>
          <select id="actv" class="field" value={editor.panels.activateOn}
            onchange={(e) => editor.setPanels({ activateOn: (e.target as HTMLSelectElement).value as ActivateOn })}>
            <option value="click">Click a panel to select it</option>
            <option value="hover">Hover over a panel to select it</option>
          </select>
          <p class="hint">The active panel glows faintly and gets the hotkeys.</p>
        </div>
      </div>
    </section>

    <section>
      <h2>Subtitles</h2>
      <div class="grid three">
        <div>
          <label class="lbl" for="wpc">Words per caption</label>
          <input id="wpc" class="field mono" type="number" min="1" max="30" bind:value={wpc} />
          <p class="hint">1 = word by word.</p>
        </div>
        <div>
          <label class="lbl" for="mc">Max characters per line</label>
          <input id="mc" class="field mono" type="number" min="10" max="80" bind:value={maxChars} />
        </div>
      </div>
    </section>

    <section>
      <h2>Filler words</h2>
      <p class="muted">Ticked words are selected by default in the filler panel.</p>
      <ul class="cats">
        {#each cats as [k, v] (k)}
          <li>
            <label><input type="checkbox" checked={v.default_on} onchange={() => toggleDefault(k)} /> {v.label}</label>
            <span class="pat mono">{k === 'repeated' ? 'same word twice in a row' : v.patterns.join('  ·  ')}</span>
            <button class="btn icon sm ghost" aria-label="Remove {v.label}" onclick={() => removeCat(k)}><Icon name="close" size={13} /></button>
          </li>
        {/each}
      </ul>
      <div class="row add">
        <input class="field" placeholder="Add a word or phrase, e.g. “basically”" bind:value={newWord}
          onkeydown={(e) => { if (e.key === 'Enter') addWord(); }} />
        <button class="btn" onclick={addWord}><Icon name="plus" size={14} />Add</button>
      </div>
    </section>

    <section>
      <h2>Updates</h2>
      <p class="muted">You have version {updates.info?.current ?? '…'}.</p>
      <label class="check"><input type="checkbox" checked={app.config?.check_updates} onchange={(e) => setChecks((e.target as HTMLInputElement).checked)} />
        <span>Look for updates when Fillers opens, and once a day<small>Asks GitHub for the latest version. Nothing about you or your projects is sent, and nothing installs until you choose Update.</small></span></label>
      <div class="row">
        <button class="btn" onclick={() => updates.check()} disabled={updates.checking}>{updates.checking ? 'Checking…' : 'Check for updates'}</button>
        <button class="btn" onclick={() => (updates.showing = 'all')}>Changelog</button>
      </div>
    </section>

    <div class="save">
      <button class="btn accent" onclick={save} disabled={saving}>{saving ? 'Saving…' : 'Save settings'}</button>
    </div>
  </main>
</div>

<style>
  .page { height: 100%; overflow: auto; }
  header { display: flex; justify-content: space-between; padding: 12px 20px; border-bottom: 1px solid var(--line); position: sticky; top: 0; background: var(--bg); z-index: 2; }
  main { max-width: 820px; margin: 0 auto; padding: 48px 28px 80px; }
  h1 { font: 400 44px/1.05 var(--font-read); letter-spacing: -0.02em; margin: 10px 0 34px; }
  section { padding: 26px 0; border-top: 1px solid var(--line); }
  h2 { font: 600 15px var(--font-ui); margin: 0 0 4px; }
  section > .muted { margin: 0 0 16px; font-size: 13px; }
  .grid { display: grid; grid-template-columns: 2fr 1fr; gap: 18px; margin-top: 14px; }
  .grid.three { grid-template-columns: repeat(3, 1fr); }
  .row { display: flex; gap: 8px; }
  .check { display: flex; gap: 10px; margin: 0 0 16px; max-width: 60ch; cursor: pointer; }
  .check input { accent-color: var(--accent); margin-top: 3px; }
  .check small { display: block; color: var(--muted); font-size: 12.5px; margin-top: 2px; }
  .hint { font-size: 11.5px; color: var(--muted); margin: 6px 0 0; }
  .ok { color: var(--text); font-size: 11px; margin-left: 6px; }
  .cats { list-style: none; padding: 0; margin: 0 0 12px; border: 1px solid var(--line); border-radius: var(--r-md); }
  .cats li { display: grid; grid-template-columns: 180px 1fr auto; align-items: center; gap: 10px; padding: 6px 10px; border-bottom: 1px solid var(--line); }
  .cats li:last-child { border-bottom: 0; }
  .cats label { display: flex; gap: 8px; align-items: center; cursor: pointer; }
  .cats input { accent-color: var(--accent); }
  .pat { font-size: 11px; color: var(--faint); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .add .field { max-width: 360px; }
  .save { position: sticky; bottom: 0; padding: 16px 0; background: linear-gradient(transparent, var(--bg) 40%); display: flex; justify-content: flex-end; }
  @media (max-width: 760px) {
    .grid, .grid.three { grid-template-columns: 1fr; }
    .cats li { grid-template-columns: 1fr auto; }
    .pat { display: none; }
  }
</style>
