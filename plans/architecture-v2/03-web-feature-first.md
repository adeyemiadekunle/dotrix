# Plan 03: Feature-First Frontend Architecture (`apps/web`)

## Goal

Transition `apps/web/src/` (139 files, ~42,800 LOC) from technical-layer folders (`screens/`, `components/`, `overlays/`, `data/`, monolithic `dotrix.css`) to a **feature-first architecture** (`app/`, `features/`, `shared/`, `shell/`), splitting the largest monolith files while keeping `packages/ui` (62 files, 9,004 LOC) as the single source of truth for generic UI primitives.

## Verified hotspots (`staging` @ `3e2c8a22`)

The top 10 files account for **~43% of the entire web codebase**:

| File | LOC | Problem | Target feature home |
| --- | --- | --- | --- |
| `dotrix.css` | 6,251 | Single global stylesheet mixing tokens, layout, chat, coding, settings, modals | Split into `app/styles/tokens.css`, `shell/shell.css`, and co-located `features/<name>/*.css` (or Tailwind/UI tokens in `packages/ui`) |
| `screens/Settings.tsx` | 3,486 | All settings tabs (Account, Models, Environments, Network, Secrets, Integrations, Workspace, Remote Control) in one file | `features/settings/sections/{Account,Models,Environments,Integrations,Workspace,RemoteControl}.tsx` |
| `screens/Chat.tsx` | 3,485 | Mixes Nova Chat, Code session views, composer, streaming, modals, and slash commands | Split into `features/chat/` and `features/coding/` with shared composer/message primitives in `shared/conversation/` |
| `overlays/Modals.tsx` | 1,464 | Global catch-all modal switchboard | Co-locate each modal inside its owning feature (`features/tasks/`, `features/projects/`, `features/coding/`, `features/settings/`) |
| `data/live.ts` | 1,269 | Monolithic API/store adapter for every domain | Split into `features/<name>/api.ts` + `shared/api/client.ts` |
| `overlays/PopLayer.tsx` | 1,214 | Popovers/pickers across all domains | Move domain pickers into owning features; keep generic popover host in `shared/overlays/` |
| `screens/Onboarding.tsx` | 1,190 | Multi-step onboarding + workspace/repo setup | `features/onboarding/{steps/,OnboardingScreen.tsx}` |
| `overlays/Drawer.tsx` | 1,134 | Issue/doc/session detail drawers in one file | Co-locate drawers inside `features/tasks/`, `features/knowledge/`, `features/coding/` |
| `components/SidePanel.tsx` | 982 | Code right-panel (Changes, Files, Terminal, Review) | `features/coding/components/SidePanel/` |
| `components/TurnViews.tsx` | 868 | Turn rendering + interactive terminal + plan cards | `features/coding/components/turns/` |

## Target directory layout

```text
apps/web/src/
├── app/                         # Router, providers, root layouts, global tokens.css
├── shell/                       # Sidebar, top bar, offline/reconnect banner, command palette
├── shared/                      # Cross-feature hooks, api helpers, formatting, generic overlays
│   ├── api/
│   ├── components/
│   ├── conversation/            # Shared prompt meta, read receipts, markdown, SSE reconnect hook
│   ├── hooks/
│   ├── lib/
│   └── types/
├── features/
│   ├── auth/
│   ├── onboarding/
│   ├── home/
│   ├── projects/
│   ├── chat/                    # Nova conversations, specialist trace, compaction, steering
│   ├── coding/                  # Kai sessions, SidePanel (Changes/Files/Terminal/Review), TurnPlan, BackgroundTasks
│   ├── tasks/                   # Issue list engine, board, task drawer
│   ├── knowledge/               # Documents, repo knowledge, graph
│   ├── automations/
│   ├── skills/                  # Skills Directory, GitHub installer, custom skill composer
│   ├── integrations/
│   ├── inbox/                   # Approvals & notifications
│   ├── settings/
│   └── workspaces/
├── demo/                        # Demo seed/mock adapter (isolated from live feature logic)
└── main.tsx
```

## Boundary rule (added to `scripts/check-boundaries.mjs`)

Extend `scripts/check-boundaries.mjs` (TypeScript AST checker already running in `CI/guards`) with one clear rule for `apps/web/src/features/`:

- A file inside `apps/web/src/features/<A>/` may import from:
  - its own folder (`./...`)
  - `apps/web/src/shared/...`
  - `packages/ui` (`@dotrix/ui`) and `packages/api-client` (`@dotrix/api-client`)
  - another feature's **public barrel only** (`features/<B>/index.ts`), never `features/<B>/components/...` or `features/<B>/state/...`.
- Generic UI primitives belong in `packages/ui`, never duplicated across `features/`.

## Incremental PR sequence

1. **PR 3A — Establish `app/`, `shared/`, and TS feature-boundary guard:**
   - Add the `features/<A>` barrel-only rule to `scripts/check-boundaries.mjs` + unit test in `scripts/tests/boundaries.test.mjs`.
   - Create `shared/conversation/` for utilities shared by both Chat and Code (`promptMeta.ts`, `sessionStatus.ts`, SSE connection status).
2. **PR 3B — Extract `features/settings/` (breaks up 3,486 LOC `Settings.tsx`):**
   - Split `Settings.tsx` into section components (`Account`, `Models`, `Environments`, `Integrations`, `Workspace`, `RemoteControl`) under `features/settings/` with a thin route wrapper.
3. **PR 3C — Extract `features/coding/` and `features/chat/` (breaks up 3,485 LOC `Chat.tsx` + `SidePanel.tsx` + `TurnViews.tsx`):**
   - Separate Code-only components (`Coding.tsx`, `SidePanel`, `TurnViews`, `TurnPlan`, `BackgroundTasks`, `CodingCommands`) into `features/coding/` and Nova Chat components (`AgentTrace`, compaction, specialist timeline) into `features/chat/`.
   - Preserves the product invariant that Chat and Code are separate, linked areas and the right-hand side panel lives in Code only.
4. **PR 3D — Extract `features/tasks/`, `features/knowledge/`, `features/skills/`, `features/inbox/`, `features/onboarding/` and split `overlays/` + `data/live.ts`:**
   - Move domain modals/drawers out of `overlays/Modals.tsx` and `overlays/Drawer.tsx` into their owning features.
   - Split `data/live.ts` into feature-owned `api.ts` modules.
5. **PR 3E — Modularize `dotrix.css` (6,251 LOC):**
   - Extract CSS variables/tokens (`app/styles/tokens.css`), shell layout (`shell/shell.css`), and feature-scoped CSS files loaded by each feature module.

## Reserved extension points

- **Swarm (post-Arch-V2):** `features/coding/components/SidePanel/` and `features/chat/` will be clean enough to add a **Swarm Board / Roster** tab and parallel Kai slice cards without touching a 3,500-LOC monolith.
- **Unified Project Conversation ([../unified-project-conversation.md](../unified-project-conversation.md)):** splitting `screens/Chat.tsx` (3,494 LOC) into `features/chat/` + `features/coding/` + `shared/conversation/` directly unlocks PR 1's single project conversation with embedded coding run cards (terminal, diff, approvals, cancel) without leaving the thread.
- **Commercial / Billing (paused):** `features/billing/` and `features/usage/` will slot directly into `features/` + `features/settings/` once pricing is defined.

## Verification

- `node scripts/check-boundaries.mjs` and `node --test scripts/tests/boundaries.test.mjs` pass.
- `pnpm --filter @dotrix/web typecheck && pnpm --filter @dotrix/web test && pnpm --filter @dotrix/web build` pass.
- Playwright E2E suite (`CI/e2e`) passes with zero regressions across Chat, Code, Settings, and Tasks.
