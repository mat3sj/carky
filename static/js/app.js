// "My day": steppers, autosave and the date picker.
const decimalSeparator = document.documentElement.lang === 'cs' ? ',' : '.';
const parseNumber = (text) => Math.max(0, parseFloat(text.replace(',', '.')) || 0);
const formatNumber = (number) => String(Math.round(number * 100) / 100).replace('.', decimalSeparator);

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
(() => {
  const form = document.querySelector('form[data-autosave]');
  if (!form) return;
  const SAVE_AFTER_MS = 800;
  const RETRY_AFTER_MS = 5000;
  const LEAVE_AFTER_MS = 3000;
  const sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });
  const note = document.getElementById('day-sync');
  let edits = 0;  // bumped by every change
  let savedEdits = 0;  // the last change the server has
  let timer = null;
  let saving = null;
  const isDirty = () => edits !== savedEdits;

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
        note.hidden = true;
        // With newer changes on the way, this answer is already out of date and would only flicker.
        if (!isDirty()) showServerParts(html);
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

  form.addEventListener('input', () => {
    edits += 1;
    clearTimeout(timer);
    timer = setTimeout(save, SAVE_AFTER_MS);
  });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    save();
  });

  // A link waits for the save (a little, when offline); a closed tab or a phone switching apps hands it to the
  // browser, which delivers it even after the page is gone.
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[href]');
    const opensHere = !link?.target && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey;
    if (!link || !opensHere || event.defaultPrevented || !isDirty()) return;
    event.preventDefault();
    Promise.race([save(), sleep(LEAVE_AFTER_MS)]).then(() => { window.location.href = link.href; });
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden' && isDirty()) navigator.sendBeacon(form.action, new FormData(form));
  });
})();

// The overview starts scrolled to today on narrow screens.
(() => {
  const scroller = document.querySelector('.table-scroll');
  const today = scroller?.querySelector('thead th.today');
  if (today) scroller.scrollLeft = today.offsetLeft - scroller.clientWidth / 2;
})();
