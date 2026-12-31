export interface ContextMenuItem {
  id: string;
  label: string;
  danger?: boolean;
  /** The one action this object is waiting for. */
  primary?: boolean;
  /** Second line, for menus whose choices need telling apart. */
  description?: string;
  /** Overrides the hint its id has in lib/hints.ts. */
  hint?: string;
  disabled?: boolean;
  /** Which menu an item belongs to. The canvas menu was a flat list of
   * twelve mixing object creation, workspace lifecycle, view controls and
   * help as equals. Grouping lets the menu separate them and lets the
   * sidebar render the create and workspace groups as visible menus. */
  group?: "create" | "workspace" | "view" | "help";
  onSelect: () => void;
}

export interface ContextMenuState {
  x: number;
  y: number;
  items: ContextMenuItem[];
}
