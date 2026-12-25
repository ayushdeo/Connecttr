import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import ContactMessages from "./ContactMessages";
import api from "../utils/api";

jest.mock("../utils/api", () => ({ __esModule: true, default: { get: jest.fn(), patch: jest.fn() } }));

const row = (id, name, status = "new") => ({
  id, name, status, topic: "investor", email: `${id}@studio.example.com`, company: "Bright Studio",
  company_url: "javascript:alert(1)", message: "We'd like a demo.", created_at: "2026-12-20T10:00:00Z",
});

test("a message can be marked answered, and a stranger's web address is never a link", async () => {
  api.get.mockResolvedValue({ data: [row("a", "Maya"), row("b", "Raj", "done")] });
  api.patch.mockResolvedValue({ data: { ok: true } });
  render(<ContactMessages />);
  expect(await screen.findByText("1 waiting for an answer")).toBeInTheDocument();
  expect(screen.queryByText(/Raj/)).toBeNull();
  expect(screen.getAllByRole("link").map(a => a.getAttribute("href"))).toEqual(["mailto:a@studio.example.com"]);

  fireEvent.click(screen.getByRole("button", { name: "Mark message from Maya as answered" }));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("No messages waiting"));
  expect(api.patch).toHaveBeenCalledWith("/site-admin/contact-requests/a", { status: "done" });
  fireEvent.click(screen.getByRole("button", { name: "Show answered (2)" }));
  expect(screen.getByText(/Raj/)).toBeInTheDocument();
});
