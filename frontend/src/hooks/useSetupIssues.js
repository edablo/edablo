// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useSetupIssues.js -- T1276.
//
// "Which setup chapter holds a broken reference", for the widget whose panel is
// open. One request, not one per chapter: collectSetupRefs tags every reference
// with its chapter and /api/config/integrity echoes the tag back, so grouping the
// answers is reading a label we set, not inferring one.
//
// Designer tooling, and the endpoint is owner-only (router_config_integrity checks
// the REAL role, View-As ignored). A designer who is not the owner therefore gets
// no dots -- the same limit the tab tombstones already live with, not a new one.
import { useMemo } from 'react';
import useConfigIntegrity from './useConfigIntegrity';
import { collectSetupRefs, issuesByChapter } from '../utils/setupIssueRefs';

export default function useSetupIssues({ config, tableId, enabled = false }) {
  const { trees, refs } = useMemo(() => collectSetupRefs(config), [config]);
  const { issues } = useConfigIntegrity({ tableId, trees, refs, enabled });
  return useMemo(() => issuesByChapter(issues), [issues]);
}
