import { invoke } from "./core.js";

/** Runtime window-menu updates by `MenuItem.id` (window menu bar items). */
export interface MenuApi {
  setChecked(itemId: string, checked: boolean): Promise<boolean>;
  setEnabled(itemId: string, enabled: boolean): Promise<boolean>;
}

export const menu: MenuApi = {
  setChecked: (itemId, checked) =>
    invoke<boolean>("menu_set_checked", { item_id: itemId, checked }),
  setEnabled: (itemId, enabled) =>
    invoke<boolean>("menu_set_enabled", { item_id: itemId, enabled }),
};
