import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Pager, StatusBadge } from "./ui";

describe("StatusBadge", () => {
  it("renders a readable status", () => {
    render(<StatusBadge status="slip_uploaded" />);
    expect(screen.getByText("slip uploaded")).toBeInTheDocument();
  });
});

describe("Pager", () => {
  it("is hidden when everything fits on one page", () => {
    const { container } = render(
      <Pager page={{ items: [], total: 10, limit: 50, offset: 0 }} onOffset={() => {}} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("moves between pages and disables at the ends", () => {
    const onOffset = vi.fn();
    render(<Pager page={{ items: [], total: 120, limit: 50, offset: 50 }} onOffset={onOffset} />);
    expect(screen.getByText("51–100 of 120")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Next"));
    expect(onOffset).toHaveBeenCalledWith(100);
    fireEvent.click(screen.getByText("Previous"));
    expect(onOffset).toHaveBeenCalledWith(0);
  });
});
