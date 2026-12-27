// SPDX-License-Identifier: AGPL-3.0-or-later
// The sign-up field of the newsletter (T2641). site/build.py puts utils/formProof.js of the panel in
// front of this and writes both as newsletter.js, only while NEWSLETTER is on.
// Nothing is asked of the server before somebody clicks into the field.
const form = document.getElementById('newsletter-form');
const status = document.getElementById('newsletter-status');
const button = form.querySelector('button');
const SAYS = {
  newsletter_address: 'Please check the address. It should look like name@example.org.',
  public_form_full: 'Many people signed up today. Please try again tomorrow.',
};

async function ask(path, options) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(), { code: data.detail?.code });
  return data;
}

const challenge = () => ask('/newsletter/challenge');
let withProof = null;
const begin = () => { withProof ||= createProofs(challenge(), challenge); };

form.addEventListener('focusin', begin, { once: true });
form.addEventListener('submit', async (event) => {
  event.preventDefault();
  begin();
  button.disabled = true;
  status.textContent = 'One moment...';
  const { email, info } = form.elements;
  try {
    await withProof(async (proof) => {
      await ask('/newsletter/sign-up', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email.value, info: info.value, proof }),
      });
      return { canRepeat: false };
    }, true);
    status.textContent = 'Almost done. Open the link in our mail and press the button there. '
      + 'If nothing comes, look in the spam folder, or you are on the list already.';
    form.hidden = true;
  } catch (err) {
    status.textContent = SAYS[err.code] || 'That did not work. Please try again in a minute.';
    button.disabled = false;
    if (err.code === 'newsletter_address') email.focus();
  }
});
