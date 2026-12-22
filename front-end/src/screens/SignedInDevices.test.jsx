import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import SignedInDevices, { describeBrowser } from "./SignedInDevices";
import api from "../utils/api";

jest.mock("../utils/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), delete: jest.fn() } }));

const CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36";
const PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/604.1";
const row = (id, user_agent, current = false) =>
  ({ id, user_agent, current, ip: "203.0.113.7", created_at: "2026-12-20T10:00:00Z", last_used_at: "2026-12-21T10:00:00Z" });

test("names common browsers", () => {
  expect(describeBrowser(CHROME)).toBe("Chrome on Windows");
  expect(describeBrowser(PHONE)).toBe("Safari on iPhone");
  expect(describeBrowser("curl/8")).toBe("Unknown browser");
});

test("another session can be signed out, this one can't", async () => {
  api.get.mockResolvedValueOnce({ data: [row("a", CHROME, true), row("b", PHONE)] })
    .mockResolvedValueOnce({ data: [row("a", CHROME, true)] });
  api.delete.mockResolvedValue({ data: { ok: true } });
  render(<SignedInDevices />);
  const mine = (await screen.findByText(/this browser/)).closest("li");
  expect(within(mine).queryByRole("button")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /sign out safari on iphone/i }));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Safari on iPhone is signed out."));
  expect(api.delete).toHaveBeenCalledWith("/auth/sessions/b");
  expect(screen.queryByRole("button")).toBeNull();
});
