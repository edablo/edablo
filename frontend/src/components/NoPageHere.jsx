// SPDX-License-Identifier: AGPL-3.0-or-later
// components/NoPageHere.jsx — T1752 S1: what to show when the requested page is
// not one this caller can open.
//
// It was one sentence for everybody: "This page doesn't exist." That is true and
// useless in three different situations, and the three want different answers:
//
//   a fresh tenant, no client sections at all  -> the owner/designer has nothing
//       to open because nothing has been built. They get the Start screen: the
//       message is not "missing", it is "here is how to begin".
//   a real user whose ROLE has no pages        -> something was built, just not
//       for them. Naming the role turns a dead end into a sentence they can
//       repeat to their administrator.
//   anything else (typo, removed page, a page
//       their role may not see)                -> unchanged, and deliberately
//       indistinguishable from "does not exist": telling a restricted user that
//       a page exists but is closed to them is an existence leak (the rule the
//       caller's own comment states).
//
// Extracted rather than written inline because InterfacePage's function sits ON
// its size cap; this also keeps the three-way decision readable in one place
// instead of nested inside a 800-line component.
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { canDesign, rolesOf, roleLabel, notPreviewing } from '../utils/roles';
import StartScreen from './StartScreen';

/** WHICH of the four answers applies. Pure, and separate from the rendering, so
 *  the decision can be checked without a DOM: it is four branches over three
 *  inputs, and the expensive mistakes here are all "the wrong reader got the
 *  wrong one" rather than anything visual.
 *
 *  `hasClientSections`: false = certainly none, undefined/null = not loaded yet.
 *  An unloaded menu must NOT produce 'start' or 'role' -- both would be claims
 *  about a tenant we have not heard from, and the second is the kind of claim a
 *  reader repeats to their administrator.
 */
export function startBranch({ canDesign: mayDesign, role, roleBlocked, hasClientSections, isOwner }) {
  if (hasClientSections === false && mayDesign) return 'start';
  // T2018: the OWNER of an empty tenant who does not hold Designer (a tenant
  // older than T1739's seeding -- measured on the management tenant `edablo`).
  // "doesn't exist" told them nothing; Designer is one toggle away in Users.
  if (hasClientSections === false && isOwner) return 'owner-setup';
  if (roleBlocked) return 'blocked';
  if (hasClientSections === false && role) return 'role';
  return 'missing';
}

/** `hasClientSections` is the caller's menu answer -- see startBranch. */
export default function NoPageHere({ user, roleBlocked, hasClientSections }) {
  const { t } = useTranslation('common');   // T2296: a non-designer reads this in their own language
  // The role a non-owner actually holds. previewRoles is not consulted on
  // purpose: View-As is a rehearsal, and rehearsing "no pages for Technician" is
  // exactly what the owner is trying to see.
  const role = (rolesOf(user) || []).find(r => r && r !== 'owner');
  const isOwner = user?.role === 'owner' && notPreviewing(user);
  const branch = startBranch({ canDesign: canDesign(user), role, roleBlocked, hasClientSections, isOwner });
  if (branch === 'start') return <StartScreen user={user} hasPage={false} />;
  if (branch === 'owner-setup') return (
    <div className="flex flex-col items-center justify-center h-full text-fg-muted gap-3" data-no-page="owner-setup">
      <p className="text-sm">{t('noPage.nothingYet')}</p>
      <p className="text-sm">{t('noPage.turnOnDesigner')}</p>
      <Link to="/workspace/users" className="text-sm text-accent hover:underline">{t('noPage.openUsers')}</Link>
    </div>
  );
  const message = branch === 'blocked'
    ? t('noPage.blocked')
    : branch === 'role'
      ? t('noPage.noPagesForRole', { role: roleLabel(role) })
      : t('noPage.missing');
  return (
    <div className="flex flex-col items-center justify-center h-full text-fg-muted gap-2" data-no-page="1">
      <p className="text-sm">{message}</p>
    </div>
  );
}
