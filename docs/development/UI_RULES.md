# Workspace UI rules

How the workspace behaves. Read this before changing `frontend/src/components/`.

The app is one page, `/workspace`. People stay on it and act on objects:
connections, graph profiles, requirements, documents, runs and reports.
`docs/PRD_AGENTIC_GRAPH_ANALYTICS_UI.md` is the authority; where this file and
the PRD disagree, the PRD wins. Colours, type and tokens are in `AGENTS.md`.

Paths below are relative to `frontend/src/components/workspace/`.

## 1. Every action has a visible path (NFR-23)

A context menu is an accelerator, never the only way to do something.

- Build an object's actions once, in `contextMenus/<object>.ts`, and register
  the object in `buildAssetMenuItems` (`contextMenus/forAsset.ts`). The right-click
  menu, the row's "More actions" button and the header buttons
  (`ObjectActionBar.tsx`) all render from builders, so an action added there
  appears in each. Do not write a second list.
- A row shows at most two actions of its own (`primaryActions` in
  `AssetExplorer.tsx`). The rest go behind "More actions".
- Workspace-level actions go in `buildWorkspaceActions` (`contextMenus/canvas.ts`),
  which also feeds the sidebar menus.
- Only actions that grant no capability, such as "Copy ID", may be left to the
  menu alone. They are listed in `ACCELERATOR_ONLY`.
- UI text may mention right-click as a shortcut, never as the way to act.
  `WorkspaceHelpOverlay.tsx` and `EmptyCanvasState.tsx` still present it as the
  way; fix the wording when you next change them.

## 2. Clicking an object only opens it

Selecting an object never changes data. Changes come from a labelled button or
menu item.

## 3. Stay on `/workspace`

- Show new work as a canvas, panel or overlay on this page, not a new route.
- Deep links are query parameters read in `frontend/src/app/workspace/page.tsx`
  (`workspaceId`, `runId`, `requirementVersion`).
- The UI ships as a static export: no server-side redirects, no server-read
  `searchParams`, and assets must work under a mount path (NFR-21).

## 4. Confirm in the app, never with browser dialogs

- `window.confirm`, `window.alert` and `window.prompt` are not used. Keep it so.
- An action that cannot be undone gets an overlay that says what will be lost.
  Follow `DeleteRunConfirmationOverlay.tsx`.
- Mark destructive menu items `danger: true`.

## 5. Group by role, not by type (NFR-23)

The asset panel is organised by what an object is for: Analyzing, Results,
Inputs, Setup (`GROUPS` in `AssetExplorer.tsx`). A collapsed group must not be
the only route to the next step, and a default that depends on loaded data is
worked out at render time.

## 6. Icons and status

- Icons come from `icons.tsx` (Lucide, drawn inline). Add one there. No emoji.
- Show status with `StatusBadge.tsx`, so it reads the same everywhere.

## 7. Adding an object type

Needs all of: a builder in `contextMenus/`, a case in `buildAssetMenuItems`, a
group in `groupOf`, a canvas or panel, loading, empty and error states, and tests
beside the source in `__tests__/`.
