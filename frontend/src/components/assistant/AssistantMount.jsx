// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/AssistantMount.jsx -- T2149: what Layout keeps of the assistant.
//
// The panel and everything under it stay out of the start-up payload: most users
// never open it, and many have no right to. Its chunk loads the first time it opens
// (at start-up when the panel was left open, since useAssistantOpen starts from the
// remembered state). Nothing inside listens before that -- the icon, its shortcut and
// the open state live in AssistantButton and assistantState.
import { Suspense } from 'react';
import lazyWithReload from '../../utils/lazyWithReload';
import { useAssistantAudience } from './AssistantButton';
import { useAssistantOpen } from './assistantState';

const AssistantPanel = lazyWithReload(() => import('./AssistantPanel'), 'assistant');

export default function AssistantMount() {
  const audience = useAssistantAudience();
  const open = useAssistantOpen();
  if (!audience || !open) return null;
  return <Suspense fallback={null}><AssistantPanel /></Suspense>;
}
