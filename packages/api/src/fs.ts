import { invoke } from "./core.js";
import type {
  FsDeleteOptions,
  FsDeleteResult,
  FsEntry,
  FsMkdirOptions,
  FsReadDirOptions,
  FsStat,
  FsTextFile,
  FsWriteOptions,
  FsWriteResult,
} from "./types.js";

/** Experimental sandboxed filesystem bridge; opt in with `[plugins] fs` + `roots`. */
export interface FsApi {
  readDir(path: string, options?: FsReadDirOptions): Promise<FsEntry[]>;
  exists(path: string): Promise<boolean>;
  stat(path: string): Promise<FsStat>;
  readText(path: string): Promise<FsTextFile>;
  writeText(
    path: string,
    content: string,
    options?: FsWriteOptions
  ): Promise<FsWriteResult>;
  mkdir(path: string, options?: FsMkdirOptions): Promise<FsStat>;
  delete(path: string, options?: FsDeleteOptions): Promise<FsDeleteResult>;
}

function compact(
  fields: Record<string, unknown>
): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(fields).filter(([, value]) => value !== undefined)
  );
}

export const fs: FsApi = {
  readDir: (path, options = {}) =>
    invoke<FsEntry[]>(
      "plugin:fs|read_dir",
      compact({
        path,
        recursive: options.recursive,
        max_entries: options.maxEntries,
      })
    ),
  exists: (path) =>
    invoke<boolean>("plugin:fs|exists", { path }),
  stat: (path) =>
    invoke<FsStat>("plugin:fs|stat", { path }),
  readText: (path) =>
    invoke<FsTextFile>("plugin:fs|read_text", { path }),
  writeText: (path, content, options = {}) =>
    invoke<FsWriteResult>(
      "plugin:fs|write_text",
      compact({
        path,
        content,
        expected_mtime: options.expectedMtime,
        create_parents: options.createParents,
      })
    ),
  mkdir: (path, options = {}) =>
    invoke<FsStat>(
      "plugin:fs|mkdir",
      compact({ path, parents: options.parents })
    ),
  delete: (path, options = {}) =>
    invoke<FsDeleteResult>(
      "plugin:fs|delete",
      compact({ path, recursive: options.recursive })
    ),
};
