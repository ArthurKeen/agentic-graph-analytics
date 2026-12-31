import { isValidElement } from "react";
import type { ReactElement, ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { WorkspaceAsset } from "@/lib/product-api/types";
import { AssetExplorer, AssetRow } from "../AssetExplorer";
import type { ContextMenuState } from "../contextMenus/types";

/** NFR-23: right-click may be an accelerator, never the only path. The
 * sidebar row used to offer its deletes on right-click alone. */

const KINDS: WorkspaceAsset["kind"][] = [
  "connection-profile",
  "graph-profile",
  "requirements",
  "document",
  "run",
  "report"
];

function asset(kind: WorkspaceAsset["kind"]): WorkspaceAsset {
  return { id: `${kind}-1`, kind, label: `My ${kind}`, description: "" };
}

function row(kind: WorkspaceAsset["kind"], onOpenMenu = vi.fn()) {
  return AssetRow({
    asset: asset(kind),
    actions: [],
    onSelect: vi.fn(),
    onContextMenu: vi.fn(),
    onOpenMenu
  });
}

function find(
  node: ReactNode,
  match: (element: ReactElement) => boolean
): ReactElement | undefined {
  if (Array.isArray(node)) {
    for (const child of node) {
      const hit = find(child, match);
      if (hit) {
        return hit;
      }
    }
    return undefined;
  }
  if (!isValidElement<{ children?: ReactNode }>(node)) {
    return undefined;
  }
  return match(node) ? node : find(node.props.children, match);
}

describe("asset row", () => {
  it.each(KINDS)("%s shows a named More actions button", (kind) => {
    const html = renderToStaticMarkup(row(kind));

    expect(html).toContain(`aria-label="More actions for My ${kind}"`);
    expect(html).toContain('aria-haspopup="menu"');
  });

  it("keeps the button apart from the row's own verbs", () => {
    const html = renderToStaticMarkup(
      AssetRow({
        asset: asset("run"),
        actions: [{ id: "start-run", label: "Start", onClick: vi.fn() }],
        onSelect: vi.fn(),
        onContextMenu: vi.fn(),
        onOpenMenu: vi.fn()
      })
    );
    const verbs = html.match(/<div class="asset-row-actions">.*?<\/div>/)?.[0];

    expect(verbs).toContain("Start");
    expect(verbs).not.toContain("More actions");
  });
});

describe("the menu behind it", () => {
  function openMenu(kind: WorkspaceAsset["kind"], onDelete = vi.fn()) {
    let menu: ContextMenuState | undefined;
    let clicked = false;
    const stopPropagation = vi.fn();
    const props = {
      assets: [asset(kind)],
      health: null,
      auditEvents: [],
      workspaceActions: [],
      analysisModes: [],
      hasGraphProfile: false,
      activeGraphProfileId: null,
      onOpenMenu: (next: ContextMenuState) => {
        menu = next;
      },
      onRequestDeleteConnectionProfile: onDelete,
      onRequestDeleteGraphProfile: onDelete,
      onRequestDeleteRun: onDelete
    } as unknown as Parameters<typeof AssetExplorer>[0];

    // Rendering supplies the hooks; the element tree gives us the handler.
    function Harness() {
      const tree = AssetExplorer(props);
      const element = find(tree, (candidate) => candidate.type === AssetRow);
      if (element && !clicked) {
        clicked = true;
        element.props.onOpenMenu({
          stopPropagation,
          currentTarget: {
            getBoundingClientRect: () => ({ left: 200, bottom: 100 })
          }
        });
      }
      return tree;
    }
    renderToStaticMarkup(<Harness />);
    return { menu, stopPropagation };
  }

  it.each([
    ["connection-profile", "delete-connection-profile"],
    ["graph-profile", "delete-graph-profile"],
    ["run", "delete-run"]
  ] as const)("%s can be deleted from it", (kind, id) => {
    const onDelete = vi.fn();
    const { menu } = openMenu(kind, onDelete);

    menu?.items.find((item) => item.id === id)?.onSelect();

    expect(onDelete).toHaveBeenCalledWith(asset(kind));
  });

  it("offers retry on a run", () => {
    expect(openMenu("run").menu?.items.map((item) => item.id)).toContain("retry-run");
  });

  it("opens under the button and survives the shell's close-on-click", () => {
    const { menu, stopPropagation } = openMenu("run");

    expect(menu).toMatchObject({ x: 200, y: 104 });
    expect(stopPropagation).toHaveBeenCalledOnce();
  });
});
