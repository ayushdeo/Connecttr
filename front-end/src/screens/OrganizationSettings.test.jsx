import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import OrganizationSettings from "./OrganizationSettings";
import api from "../utils/api";

jest.mock("../utils/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), delete: jest.fn(), patch: jest.fn() } }));
jest.mock("../context/AuthContext", () => { const user = { id: "u", role: "owner" }; return { useAuth: () => ({ user }) }; });
jest.mock("./OrgControls", () => () => null);

test("a new invite shows its link even when the browser refuses to copy it", async () => {
  api.get.mockResolvedValue({ data: [] });
  api.post.mockResolvedValue({ data: { ok: true, invite_link: "https://app.example/login?invite=t" } });
  render(<OrganizationSettings />);
  fireEvent.change(screen.getByPlaceholderText("colleague@company.com"), { target: { value: "sam@studio.example.com" } });
  fireEvent.click(screen.getByRole("button", { name: /create invite link/i }));
  await waitFor(() => expect(screen.getByLabelText("Invite link")).toHaveValue("https://app.example/login?invite=t"));
  expect(screen.getByRole("status")).toHaveTextContent("Copy this link and send it to sam@studio.example.com");
});
