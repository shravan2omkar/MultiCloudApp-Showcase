export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function providerLabel(provider: string): string {
  switch (provider) {
    case "aws":
      return "AWS";
    case "gcp":
      return "Google Cloud";
    case "oci":
      return "Oracle Cloud";
    default:
      return provider.toUpperCase();
  }
}

export function providerLongName(provider: string): string {
  switch (provider) {
    case "aws":
      return "Amazon Web Services";
    case "gcp":
      return "Google Cloud Platform";
    case "oci":
      return "Oracle Cloud Infrastructure";
    default:
      return provider;
  }
}

export function humanize(value: string): string {
  return value
    .replace(/[_:.]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase())
    .trim();
}

export function stateTone(state: string): "ok" | "warn" | "danger" | "neutral" | "info" {
  const normalized = state.toUpperCase();
  if (["RUNNING", "VALIDATED", "SUCCESS", "VERIFIED", "ELIGIBLE", "ACCEPTED"].includes(normalized)) {
    return "ok";
  }
  if (["PENDING", "STARTING", "STOPPING", "REBOOTING", "REQUIRES_VERIFICATION", "POTENTIALLY_CHARGEABLE"].includes(normalized)) {
    return "warn";
  }
  if (["FAILED", "FAILURE", "BLOCKED", "INELIGIBLE", "INVALID", "TERMINATED", "ERROR"].includes(normalized)) {
    return "danger";
  }
  if (["STOPPED", "TERMINATING", "UNKNOWN"].includes(normalized)) {
    return "neutral";
  }
  return "info";
}

export function decisionTone(status: string): "ok" | "warn" | "danger" | "neutral" | "info" {
  switch (status) {
    case "eligible":
      return "ok";
    case "potentially_chargeable":
    case "requires_verification":
      return "warn";
    case "blocked":
    case "ineligible":
      return "danger";
    default:
      return "info";
  }
}

export function describeDecision(status: string): string {
  switch (status) {
    case "eligible":
      return "Eligible — requires explicit confirmation";
    case "potentially_chargeable":
      return "Blocked — potentially chargeable";
    case "requires_verification":
      return "Blocked — verification required";
    case "ineligible":
      return "Blocked — ineligible";
    case "blocked":
      return "Blocked by policy";
    default:
      return humanize(status);
  }
}

export function formatMemoryMb(memoryMb: number): string {
  if (memoryMb >= 1024) {
    const gb = memoryMb / 1024;
    return `${Number.isInteger(gb) ? gb : gb.toFixed(2)} GB`;
  }
  return `${memoryMb} MB`;
}

export function formatJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function randomIdempotencyKey(prefix: string): string {
  const random = Math.random().toString(36).slice(2, 10);
  return `${prefix}-${Date.now()}-${random}`.slice(0, 100);
}
