export class InvokeError extends Error {
  readonly code: string;
  readonly details?: unknown;

  constructor(message: string, code: string, details?: unknown) {
    super(message);
    this.name = "InvokeError";
    this.code = code;
    if (details !== undefined) {
      this.details = details;
    }
  }
}
