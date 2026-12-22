'use strict';

// The page is already readable without scripts. Show one case at a time when enhanced.
const scenes = document.querySelectorAll('[data-scene]');
const choices = document.querySelectorAll('[data-choice]');
const switcher = document.querySelector('.switcher');
if (switcher) {
  const title = document.querySelector('.demo h1');
  const mainTitle = title.textContent;
  const status = document.getElementById('announce');
  function clearHighlights() {
    document.querySelectorAll('.active').forEach(el => el.classList.remove('active'));
  }
  function select(key, announce = true) {
    clearHighlights();
    title.textContent = key === 'more' ? 'Can Fulmar go to binding?' : mainTitle;
    for (const scene of scenes) {
      scene.hidden = scene.dataset.scene !== key;
      if (announce && !scene.hidden) status.textContent =
        scene.getAttribute('aria-label') + '. ' + scene.querySelector('h2').textContent;
    }
    for (const btn of choices) btn.setAttribute('aria-pressed', String(btn.dataset.choice === key));
    for (const panel of document.querySelectorAll('details')) panel.open = false;
  }
  for (const btn of choices) btn.addEventListener('click', () => select(btn.dataset.choice));
  for (const claim of document.querySelectorAll('.claim')) {
    claim.addEventListener('click', event => {
      event.preventDefault();
      clearHighlights();
      const target = document.getElementById(claim.hash.slice(1));
      claim.classList.add('active');
      target.classList.add('active');
      target.focus({preventScroll:true});
      target.scrollIntoView({block:'nearest'});
    });
  }
  document.getElementById('reset').addEventListener('click', () => select('latest'));
  // Allow direct links to an original, including in a different case.
  function useFragment() {
    const message = document.getElementById(location.hash.slice(1));
    const parent = message?.closest('[data-scene]');
    select(parent?.dataset.scene || 'latest', false);
    if (parent) message.focus();
  }
  switcher.hidden = false;
  useFragment();
  window.addEventListener('hashchange', useFragment);
}

const filter = document.getElementById('q');
if (filter) {
  const index = {
    quickstart:'python setup install guided demo doctor offline prompt cost model',
    import:'shards zip json jsonl ChatGPT Claude Codex attachments duplication Gemini branch metadata account text',
    privacy:'cost paid API key shared consent hosting encryption backups provider withdraw offline',
    mcp:'Codex Claude stdio protocol configuration connection assistant offline public URL disconnect test',
    decisions:'rehearsal correction proof changing chronology citation',
    evaluation:'testing accuracy question assertions known results coverage',
    research:'RAG retrieval study preprint methods limitation',
    troubleshooting:'recover restore FTS5 SQLite interpreter diagnostic missing stale refresh backup'
  };
  function update() {
    let count = 0;
    const words = filter.value.trim().toLowerCase().split(/\s+/);
    for (const row of document.querySelectorAll('[data-page]')) {
      const text = (row.textContent + ' ' + index[row.dataset.page] + ' ' + (window.guideText?.[row.dataset.page] || '')).toLowerCase();
      row.hidden = !words.every(word => text.includes(word));
      if (!row.hidden) count++;
    }
    document.getElementById('matches').textContent = count ? count + (count === 1 ? ' topic' : ' topics') :
      'No topics found. Try a shorter phrase.';
  }
  filter.addEventListener('input', update);
  filter.parentElement.hidden = false;
  update();
}
if (navigator.clipboard?.writeText) {
  for (const block of document.querySelectorAll('pre')) {
    const code = block.querySelector('code');
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Copy';
    button.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(code.textContent);
        button.textContent = 'Copied';
      } catch {
        const range = document.createRange();
        range.selectNodeContents(code);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        button.textContent = 'Selected for manual copy';
      }
      window.setTimeout(() => { button.textContent = 'Copy'; }, 2500);
    });
    block.prepend(button);
  }
}

const toggle = document.getElementById('toggle');
if (toggle) {
  const menu = document.getElementById('links');
  const mobile = matchMedia('(max-width: 840px)');
  function show(open) {
    toggle.hidden = !mobile.matches;
    toggle.setAttribute('aria-expanded', String(open));
    menu.hidden = mobile.matches && !open;
    toggle.textContent = open ? 'Close' : 'Menu';
  }
  toggle.addEventListener('click', () => show(menu.hidden));
  mobile.addEventListener('change', () => show(false));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && mobile.matches && !menu.hidden) {
      show(false);
      toggle.focus();
    }
  });
  show(false);
}

const controls = document.querySelector('.controls');
if (controls) {
  const buttons = controls.querySelectorAll('[data-state]');
  function pick(key) {
    for (const el of document.querySelectorAll('[data-record]')) el.hidden = el.dataset.record !== key;
    for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.state === key));
  }
  for (const button of buttons) button.addEventListener('click', () => {
    pick(button.dataset.state);
    history.replaceState({record: button.dataset.state}, '');
  });
  pick(Array.from(buttons).some(b => b.dataset.state === history.state?.record) ? history.state.record : 'h3');
  controls.hidden = false;
}
