// SPDX-License-Identifier: AGPL-3.0-or-later
// T2705, T2713: the limits of a file field (maxFiles, maxFileMb / maxTotalMb), said
// BEFORE the upload starts. The server judges again at the write
// (backend/file_size_limits.py); same codes, same sentences.
import i18next from 'i18next';

const MB = 1024 * 1024;
// MB for a sentence, rounded UP to one decimal: never reads as inside the limit.
const mb = bytes => Math.ceil((bytes * 10) / MB) / 10;

/** The refusal for a cell that takes no more files, or null. */
export function noRoom(limits, existing = [], adding = 1) {
  const most = limits?.maxFiles, total = (existing || []).length + adding;
  return most && total > most ? { code: 'too_many_files', params: { total, limit: most } } : null;
}

/** Which of `picked` fit next to `existing`: {keep, refused:[{code, params}]}.
 *  `limits` is anything carrying maxFiles / maxFileMb / maxTotalMb (a field, a schema entry). */
export function splitBySize(picked, limits, existing = []) {
  const one = limits?.maxFileMb, total = limits?.maxTotalMb;
  let used = (existing || []).reduce((sum, f) => sum + (f?.size || 0), 0);
  const keep = [], refused = [];
  let over = false;
  for (const file of picked) {
    const size = file.size || 0;
    const name = file.visible_name || file.name;
    if (one && size > one * MB) {
      refused.push({ code: 'file_too_large', params: { name, size: mb(size), limit: one } });
    } else if (total && used + size > total * MB) {
      refused.push({ code: 'files_total_too_large', params: { name, size: mb(used + size), limit: total } });
    } else if (noRoom(limits, existing, keep.length + 1)) {
      over = true;   // said once, below: how many there would be
    } else {
      used += size;
      keep.push(file);
    }
  }
  if (over) refused.push(noRoom(limits, existing, picked.length - refused.length));
  return { keep, refused };
}

/** One line per refused file, in the interface language. */
export function sizeNote(refused) {
  return refused.map(r => i18next.t(`errors.${r.code}${r.code === 'files_total_too_large' && r.params.name ? '_named' : ''}`,
    { ns: 'common', ...r.params })).join('\n');   // the server's refusal of a total names no file
}

/** What is wrong with the two inputs of the field editor, or null. */
export function fileSizeSettingError(oneMb, totalMb, ceilingMb) {
  const one = parseInt(oneMb, 10), total = parseInt(totalMb, 10);
  if (one === 0 || total === 0) return 'A size limit is at least 1 MB';
  if (ceilingMb && one > ceilingMb) return `Max size per file cannot be above the server's ${ceilingMb} MB`;
  if (one && total && total < one) return 'Max total size cannot be smaller than max size per file';
  return null;
}
