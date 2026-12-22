import { InvokeError } from "./errors.js";
import type { PywingBridge } from "./types.js";

export const PYWING_API_VERSION = "0.1.0-rc.1";
export const BRIDGE_PROTOCOL_VERSION = 1;

const STABLE_VERSION = /^\d+\.\d+\.\d+$/;
const PRERELEASE_VERSION = /^(\d+\.\d+\.\d+)(?:(a|b|rc)(\d+)|-(alpha|beta|rc)\.(\d+))$/i;

/** Normalize PEP 440 and npm prerelease spellings used by lockstep releases. */
export function normalizePackageVersion(value: unknown): string | null {
  if (typeof value !== "string") {
    return null;
  }
  const text = value.trim().toLowerCase();
  if (STABLE_VERSION.test(text)) {
    return text;
  }
  const match = PRERELEASE_VERSION.exec(text);
  if (!match) {
    return null;
  }
  const prefix = match[2] ?? match[4];
  const normalizedPrefix =
    prefix === "a" || prefix === "alpha"
      ? "a"
      : prefix === "b" || prefix === "beta"
        ? "b"
        : "rc";
  return `${match[1]}-${normalizedPrefix}.${match[3] ?? match[5]}`;
}

function printable(value: unknown): string {
  if (value === undefined) {
    return "missing";
  }
  if (typeof value === "string") {
    return JSON.stringify(value);
  }
  return String(value);
}

function fail(
  message: string,
  reason: string,
  actual: Record<string, unknown>
): never {
  throw new InvokeError(
    `${message} Install matching versions of pywing and @pywing/api, or pin both packages to the same release.`,
    "version_mismatch",
    {
      reason,
      expected: {
        pywingVersion: PYWING_API_VERSION,
        protocolVersion: BRIDGE_PROTOCOL_VERSION,
      },
      actual,
    }
  );
}

export function assertBridgeCompatible(bridge: PywingBridge): void {
  const runtime = bridge.runtime;
  if (!runtime || typeof runtime !== "object") {
    fail(
      "pywing bridge version metadata is missing or invalid.",
      "invalid_metadata",
      { runtime: printable(runtime) }
    );
  }

  const protocolVersion = runtime.protocolVersion;
  if (!Number.isInteger(protocolVersion)) {
    fail(
      `pywing bridge protocol version is missing or invalid (${printable(protocolVersion)}).`,
      "invalid_protocol",
      { protocolVersion: printable(protocolVersion) }
    );
  }
  if (protocolVersion !== BRIDGE_PROTOCOL_VERSION) {
    fail(
      `pywing bridge protocol mismatch: backend protocol ${protocolVersion}, frontend protocol ${BRIDGE_PROTOCOL_VERSION}.`,
      "protocol_mismatch",
      { protocolVersion }
    );
  }

  const backendVersion = runtime.pywingVersion;
  const normalizedBackend = normalizePackageVersion(backendVersion);
  const normalizedFrontend = normalizePackageVersion(PYWING_API_VERSION);
  if (!normalizedBackend || !normalizedFrontend) {
    fail(
      `pywing package version is missing or invalid (backend=${printable(backendVersion)}, frontend=${JSON.stringify(PYWING_API_VERSION)}).`,
      "invalid_package_version",
      { pywingVersion: printable(backendVersion) }
    );
  }
  if (normalizedBackend !== normalizedFrontend) {
    fail(
      `pywing frontend/backend version mismatch: @pywing/api ${PYWING_API_VERSION} with pywing ${String(backendVersion)}.`,
      "package_mismatch",
      { pywingVersion: backendVersion }
    );
  }
}
