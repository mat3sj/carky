// "My day" and the gym: steppers, autosave and the date picker.
const decimalSeparator = document.documentElement.lang === 'cs' ? ',' : '.';
const parseNumber = (text) => Math.max(0, parseFloat(text.replace(',', '.')) || 0);
const formatNumber = (number) => String(Math.round(number * 100) / 100).replace('.', decimalSeparator);
const sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-step]');
  if (!button) return;
  const input = button.parentElement.querySelector('input');
  input.value = formatNumber(Math.max(0, parseNumber(input.value) + parseFloat(button.dataset.step)));
  input.dispatchEvent(new Event('input', { bubbles: true }));
});

document.addEventListener('change', (event) => {
  const input = event.target.closest('input[data-day-url]');
  if (input?.value) window.location.href = input.dataset.dayUrl.replace('DATE', input.value);
});

// The server hears about changes in the background once the user pauses, one request at a time, so ten taps on +
// cost one request instead of ten and nobody waits for an answer. Its answer refreshes the parts marked
// data-server-part (summary, checklist, rings, errors); the inputs stay as they are.
//
// With a draft ({read, write}), what the server doesn't have yet is also kept in the browser, and put back when the
// page opens again: a closed tab or a gym without signal loses nothing. A draft is put back only onto the version
// it was made from (data-saved-at, from the server), never over changes made since on another device.
function autosave(form, draft = null) {
  const SAVE_AFTER_MS = 800;
  const RETRY_AFTER_MS = 5000;
  const LEAVE_AFTER_MS = 3000;
  const note = document.querySelector('[data-sync-note]');
  const draftKey = `draft:${form.action}`;
  let edits = 0;  // bumped by every change
  let savedEdits = 0;  // the last change the server has
  let timer = null;
  let saving = null;
  const isDirty = () => edits !== savedEdits;

  // Private browsing or a full storage just means no draft.
  function keepDraft() {
    if (!draft) return;
    try {
      localStorage.setItem(draftKey, JSON.stringify({ basedOn: form.dataset.savedAt, state: draft.read() }));
    } catch (error) { /* no draft */ }
  }
  function dropDraft() {
    try { localStorage.removeItem(draftKey); } catch (error) { /* no draft */ }
  }

  function showServerParts(html) {
    const page = new DOMParser().parseFromString(html, 'text/html');
    for (const part of page.querySelectorAll('[data-server-part]')) {
      document.getElementById(part.id)?.replaceWith(part);
    }
  }

  async function sendUntilSaved() {
    while (isDirty()) {
      const sending = edits;
      try {
        const response = await fetch(form.action, {
          method: 'POST',
          body: new FormData(form),
          headers: { 'X-Autosave': '1' },
        });
        // A redirect means the session is gone and the sign-in page came back.
        if (!response.ok || response.redirected) throw new Error(`Autosave answered ${response.status}`);
        const html = await response.text();
        savedEdits = sending;
        if (response.headers.has('X-Saved-At')) form.dataset.savedAt = response.headers.get('X-Saved-At');
        note.hidden = true;
        // With newer changes on the way, this answer is already out of date and would only flicker.
        if (isDirty()) {
          keepDraft();  // now made from the version just saved
        } else {
          if (draft) dropDraft();
          showServerParts(html);
        }
      } catch (error) {
        note.hidden = false;
        await sleep(RETRY_AFTER_MS);
      }
    }
  }

  function save() {
    clearTimeout(timer);
    saving ??= sendUntilSaved().finally(() => { saving = null; });
    return saving;
  }

  function changed() {
    edits += 1;
    keepDraft();
    clearTimeout(timer);
    timer = setTimeout(save, SAVE_AFTER_MS);
  }

  form.addEventListener('input', changed);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    save();
  });

  // A link or another form waits for the save (a little, when offline); a closed tab or a phone switching apps
  // hands it to the browser, which delivers it even after the page is gone.
  const leave = (go) => { Promise.race([save(), sleep(LEAVE_AFTER_MS)]).then(go); };
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[href]');
    const opensHere = !link?.target && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey;
    if (!link || !opensHere || event.defaultPrevented || !isDirty()) return;
    event.preventDefault();
    leave(() => { window.location.href = link.href; });
  });
  const released = new WeakSet();
  document.addEventListener('submit', (event) => {
    const other = event.target;
    if (other === form || released.has(other) || event.defaultPrevented || !isDirty()) return;
    event.preventDefault();
    leave(() => {
      released.add(other);
      other.requestSubmit(event.submitter);
    });
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden' && isDirty()) navigator.sendBeacon(form.action, new FormData(form));
  });

  if (draft) {
    let kept = null;
    try { kept = JSON.parse(localStorage.getItem(draftKey)); } catch (error) { /* no draft */ }
    if (kept && kept.basedOn === form.dataset.savedAt) {
      draft.write(kept.state);
      changed();
    } else if (kept) {
      dropDraft();
    }
  }
  return { changed };
}

// The gym: the page keeps the workout's exercises and sets itself and sends all of it (see gym/forms.py).
function gym(form) {
  const FIELDS = ['weight', 'reps', 'seconds'];
  const exercises = JSON.parse(document.getElementById('gym-exercises').textContent);
  const blocks = form.querySelector('[data-blocks]');
  const blockTemplate = document.getElementById('gym-block').content.firstElementChild;
  const setTemplate = document.getElementById('gym-set').content.firstElementChild;
  const blockOf = (exerciseId) => blocks.querySelector(`[data-exercise="${exerciseId}"]`);
  const valuesOf = (row) => Object.fromEntries(FIELDS.map((name) => [name, row.querySelector(`[name=${name}]`).value]));
  const lastSet = (block) => [...block.querySelectorAll('.set')].at(-1);

  function addBlock(exerciseId) {
    const exercise = exercises[exerciseId];
    const block = blockTemplate.cloneNode(true);
    block.dataset.exercise = exerciseId;
    block.dataset.kind = exercise.kind;
    const name = block.querySelector('[data-name]');
    name.textContent = exercise.name;
    name.href = exercise.url;
    const meta = block.querySelector('[data-server-part]');
    meta.id = `gym-meta-${exerciseId}`;
    meta.textContent = exercise.last;
    blocks.append(block);
    return block;
  }

  function addSet(block, values) {
    const row = setTemplate.cloneNode(true);
    row.querySelector('[name=exercise]').value = block.dataset.exercise;
    for (const name of FIELDS) row.querySelector(`[name=${name}]`).value = values?.[name] ?? '';
    block.querySelector('.sets').append(row);
  }

  // Another set of an exercise already in the workout copies its last set; a new one starts from last time.
  function addExercise(exerciseId) {
    if (!exercises[exerciseId]) return;
    const existing = blockOf(exerciseId);
    const block = existing ?? addBlock(exerciseId);
    addSet(block, existing ? valuesOf(lastSet(existing)) : exercises[exerciseId].prefill);
    block.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }

  const { changed } = autosave(form, {
    read: () => ({
      note: form.elements.note.value,
      sets: [...blocks.querySelectorAll('.set')].map((row) => ({
        exercise: row.querySelector('[name=exercise]').value,
        ...valuesOf(row),
      })),
    }),
    write: (state) => {
      blocks.replaceChildren();
      for (const workoutSet of state.sets) {
        if (exercises[workoutSet.exercise]) addSet(blockOf(workoutSet.exercise) ?? addBlock(workoutSet.exercise), workoutSet);
      }
      form.elements.note.value = state.note;
    },
  });

  form.addEventListener('click', (event) => {
    const addButton = event.target.closest('[data-add-set]');
    if (addButton) {
      const block = addButton.closest('[data-exercise]');
      addSet(block, valuesOf(lastSet(block)));
      changed();
      return;
    }
    const removeButton = event.target.closest('[data-remove-set]');
    if (removeButton) {
      const block = removeButton.closest('[data-exercise]');
      removeButton.closest('.set').remove();
      if (!block.querySelector('.set')) block.remove();
      changed();
    }
  });

  form.querySelector('[data-add-exercise]').addEventListener('change', (event) => {
    const select = event.target;
    if (!select.value) return;
    addExercise(select.value);
    select.value = '';
    changed();
  });

  // An exercise just added to the list comes back as ?add=<id>, to go into the workout.
  const url = new URL(window.location.href);
  const added = url.searchParams.get('add');
  if (added) {
    url.searchParams.delete('add');
    window.history.replaceState(null, '', url);
    if (!blockOf(added)) {
      addExercise(added);
      changed();
    }
  }
}

(() => {
  const dayForm = document.querySelector('form[data-autosave="day"]');
  if (dayForm) autosave(dayForm);
  const gymForm = document.querySelector('form[data-autosave="gym"]');
  if (gymForm) gym(gymForm);
})();

// The overview starts scrolled to today on narrow screens.
(() => {
  const scroller = document.querySelector('.table-scroll');
  const today = scroller?.querySelector('thead th.today');
  if (today) scroller.scrollLeft = today.offsetLeft - scroller.clientWidth / 2;
})();
