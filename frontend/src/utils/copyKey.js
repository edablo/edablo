// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/copyKey.js -- T2436: the key of "My copy", made and used ONLY in this browser.
//
// The private key is written to a file the owner keeps. It is never sent to the server,
// never put in storage and never logged. The file is the plain format of the `age`
// program, so a copy opens without us too:  age -d -i edablo-key-acme.txt copy.zip.age
import { Decrypter, generateX25519Identity, identityToRecipient } from 'age-encryption';

const KEY_LINE = /^AGE-SECRET-KEY-1[0-9A-Z]+$/;

/** A fresh pair: {identity (private), recipient (public)}. */
export async function newKey() {
  const identity = await generateX25519Identity();
  return { identity, recipient: await identityToRecipient(identity) };
}

/** The text of the key file. */
export function keyFileText({ identity, recipient }, tenant, at = new Date()) {
  return [
    `# edablo: the key that opens copies of ${tenant}`,
    '# Keep it in a safe place, not next to the copies. Nobody can make it again.',
    `# created: ${at.toISOString()}`,
    `# public key: ${recipient}`,
    identity, '',
  ].join('\r\n');
}

/** The private key in a key file, or null when the file holds none. */
export function readKeyFile(text) {
  return (text || '').split(/\r?\n/).map(l => l.trim()).find(l => KEY_LINE.test(l)) || null;
}

/** What a chosen file is, by its first bytes: 'copy' (encrypted), 'key' or 'other'. */
export async function fileKind(file) {
  const head = await file.slice(0, 65536).text();
  if (head.startsWith('age-encryption.org/')) return 'copy';
  return readKeyFile(head) ? 'key' : 'other';
}

/** Open the server's base64 sample. Throws when the key is not the right one. */
export async function openSample(identity, sample) {
  const d = new Decrypter();
  d.addIdentity(identity);
  return d.decrypt(Uint8Array.from(atob(sample), c => c.charCodeAt(0)), 'text');
}

/** The plaintext of a copy as a stream: a copy can be larger than the memory. */
export async function openCopy(identity, file) {
  const d = new Decrypter();
  d.addIdentity(identity);
  return d.decrypt(file.stream());
}
