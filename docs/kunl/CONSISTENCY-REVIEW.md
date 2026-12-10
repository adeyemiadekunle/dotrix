# Cross-specification consistency review

Proposed resolutions for owner approval; original specifications retained unchanged. Review is a targeted cross-document review, not a complete line-by-line audit or source-code verification.

| Area | Finding | Proposed resolution |
|---|---|---|
| 02, 05, 09, 12, 13 | Local/scratch appear in P0 or parity language, while first slice is GitHub-only. | R3 internal slice GitHub-only; R6 mandatory for any advertised local/scratch source. |
| 05, 06, 13, 14 | Team handoff target requires enabled Team; narrowed solo pilot cannot demonstrate it. | Record solo-only pilot separately; do not mark R7 or team pilot target passed without evidence. |
| 07, 08, 09 | Shared runtime could be read as merging run tables. | Share policy and lifecycle contracts; retain distinct ledgers until separately approved migration. |
| 09, 10, 13 | Five helpers could be interpreted as universal limit. | Five is unified ACP Project Chat cap; verify adapter-specific limits. |
| 05, 09, 10 | Auto approval could imply unrestricted publication. | Manual proposed default; effective policy caps and mandatory human gates apply regardless of mode. |
| 07, 08, 10 | Private evidence versus audit retention and deletion. | Define redacted audit visibility and retention before migration; no implicit session detachment. |
| 12, 13 | Local execution appears in infrastructure pilot before parity proven. | Only include verified local environments; no silent fallback. |
| 04, 12, 13 | Subscription prices and allowances could be treated as commitments. | Hypotheses until invoices, provider terms and margins validated. |
| 13, 14 | Schedule versus gate completion. | Gates override dates; 12 weeks assumes parallel staffing, not solo capacity. |
| 05, 06, 11 | Signup choice versus invite/deep-link routing. | Explicit destination wins; preference is navigation only. |

Open decisions: exact schema and route names, approval expiry, retention, supported runtime matrix, Team flag, distributed limits, RPO/RTO, commercial terms, staffing. No blocker is resolved merely by this review.
