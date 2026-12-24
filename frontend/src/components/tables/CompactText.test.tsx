import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CompactText } from "./CompactText";

describe("CompactText", () => {
  it("keeps short text directly readable", () => {
    const { container } = render(<CompactText text="Customer will call tomorrow." />);
    expect(screen.getByText("Customer will call tomorrow.")).toBeVisible();
    expect(container.querySelector("details")).toBeNull();
  });
  it("preserves complete long text in an expandable native disclosure", () => {
    const text = "Original status and history. ".repeat(20);
    const { container } = render(<CompactText text={text} />);
    const details = container.querySelector("details")!;
    expect(details).not.toHaveAttribute("open");
    fireEvent.click(container.querySelector("summary")!);
    expect(details).toHaveAttribute("open");
    expect(container.querySelector(".crm-complete-text")?.textContent).toBe(text);
    fireEvent.click(container.querySelector("summary")!);
    expect(details).not.toHaveAttribute("open");
  });
});
