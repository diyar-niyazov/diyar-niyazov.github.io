// Email links open a centered box instead of launching a mail app (the link is still a plain mailto: without JS).
// The box shows no address: "copy address" copies it, "open mail app" follows the link that was clicked.
const dialog = document.getElementById('email-dialog') as HTMLDialogElement | null;
const triggers = document.querySelectorAll<HTMLAnchorElement>('a[data-email-popup]');

if (dialog && triggers.length && typeof dialog.showModal === 'function') {
  const note = document.getElementById('email-note')!;
  const openLink = document.getElementById('email-open') as HTMLAnchorElement;
  const address = dialog.dataset.address ?? '';

  for (const trigger of triggers) {
    trigger.addEventListener('click', (e) => {
      e.preventDefault();
      openLink.href = trigger.href; // keeps the subject line on "Reply via email"
      note.textContent = '';
      dialog.showModal();
    });
  }

  document.getElementById('email-close')!.addEventListener('click', () => dialog.close());
  // A click outside the box (on the dimmed area) closes it; clicks inside the box do not.
  dialog.addEventListener('click', (e) => {
    const r = dialog.getBoundingClientRect();
    const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    if (!inside) dialog.close();
  });

  document.getElementById('email-copy')!.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(address);
      note.textContent = 'copied';
    } catch {
      note.textContent = 'could not copy; use "open mail app"';
    }
  });
}
