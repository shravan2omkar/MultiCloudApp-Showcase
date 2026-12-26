import { describe, expect, it } from "vitest";

import {
  decisionTone,
  describeDecision,
  formatDate,
  formatMemoryMb,
  humanize,
  providerLabel,
  providerLongName,
  randomIdempotencyKey,
  stateTone,
} from "../format";

describe("format helpers", () => {
  it("maps provider labels", () => {
    expect(providerLabel("aws")).toBe("AWS");
    expect(providerLabel("gcp")).toBe("Google Cloud");
    expect(providerLabel("oci")).toBe("Oracle Cloud");
    expect(providerLongName("oci")).toBe("Oracle Cloud Infrastructure");
  });

  it("humanizes snake_case values", () => {
    expect(humanize("requires_verification")).toBe("Requires Verification");
    expect(humanize("create_instance")).toBe("Create Instance");
  });

  it("assigns state tones", () => {
    expect(stateTone("RUNNING")).toBe("ok");
    expect(stateTone("STOPPED")).toBe("neutral");
    expect(stateTone("PENDING")).toBe("warn");
    expect(stateTone("FAILED")).toBe("danger");
  });

  it("describes policy decisions without over-claiming free", () => {
    expect(describeDecision("eligible")).toContain("explicit confirmation");
    expect(describeDecision("potentially_chargeable")).toContain("Blocked");
    expect(decisionTone("eligible")).toBe("ok");
    expect(decisionTone("blocked")).toBe("danger");
  });

  it("formats memory", () => {
    expect(formatMemoryMb(512)).toBe("512 MB");
    expect(formatMemoryMb(1024)).toBe("1 GB");
    expect(formatMemoryMb(1536)).toBe("1.50 GB");
  });

  it("handles missing dates", () => {
    expect(formatDate(null)).toBe("—");
    expect(formatDate(undefined)).toBe("—");
  });

  it("creates bounded idempotency keys", () => {
    const key = randomIdempotencyKey("create");
    expect(key.startsWith("create-")).toBe(true);
    expect(key.length).toBeLessThanOrEqual(100);
  });
});
