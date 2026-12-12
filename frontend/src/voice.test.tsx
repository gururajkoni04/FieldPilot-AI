import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Badge } from "./components/ui";
import { mergeTranscript } from "./pages/Voice";
import { statusLabel } from "./api";

describe("mergeTranscript", () => {
  it("appends partials from the same speaker", () => {
    let l = mergeTranscript([], "agent", "Machine ");
    l = mergeTranscript(l, "agent", "found");
    expect(l).toHaveLength(1);
    expect(l[0].text).toBe("Machine found");
  });
  it("starts a new bubble when the speaker changes and closes the previous one", () => {
    let l = mergeTranscript([], "user", "hello");
    l = mergeTranscript(l, "agent", "hi");
    expect(l).toHaveLength(2);
    expect(l[0].closed).toBe(true);
  });
  it("final typed messages never merge", () => {
    let l = mergeTranscript([], "user", "a", true);
    l = mergeTranscript(l, "user", "b", true);
    expect(l).toHaveLength(2);
  });
});

describe("Badge", () => {
  it("renders readable status text", () => {
    render(<Badge value="pending_approval" />);
    expect(screen.getByText("pending approval")).toBeInTheDocument();
    expect(statusLabel("out_of_stock")).toBe("out of stock");
  });
});
