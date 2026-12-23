import { invoke } from "./core.js";

/** Runtime window-menu updates by `MenuItem.id` (window menu bar items). */
export interface MenuApi {
  setChecked(itemId: string, checked: boolean): Promise<boolean>;
  setEnabled(itemId: string, enabled: boolean): Promise<boolean>;
  popup(
    items: Array<PopupMenuItem | null>,
    options?: PopupMenuOptions
  ): Promise<string | null>;
}

export interface PopupMenuItem {
  id: string;
  label: string;
  enabled?: boolean;
  checked?: boolean;
  accelerator?: string;
  submenu?: PopupMenuItem[];
}

export interface PopupMenuOptions {
  /** CSS client X (same as event.clientX); requires y. Omit both to use cursor. */
  x?: number;
  /** CSS client Y (same as event.clientY); requires x. Omit both to use cursor. */
  y?: number;
}

function compact(
  fields: Record<string, unknown>
): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(fields).filter(([, value]) => value !== undefined)
  );
}

export const menu: MenuApi = {
  setChecked: (itemId, checked) =>
    invoke<boolean>("menu_set_checked", { item_id: itemId, checked }),
  setEnabled: (itemId, enabled) =>
    invoke<boolean>("menu_set_enabled", { item_id: itemId, enabled }),
  popup: (items, options = {}) =>
    invoke<string | null>(
      "menu_popup",
      compact({ items, x: options.x, y: options.y })
    ),
};
