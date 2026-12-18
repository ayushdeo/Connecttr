import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Contact from "./Contact";
import Pricing from "./Pricing";
import { NotFound } from "./StatusPages";

jest.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: null, loading: false }) }));

const at = (ui, path = "/") => render(<MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>);

afterEach(() => { delete global.fetch; });

test("contact form explains every problem and focuses the first one", () => {
  at(<Contact />, "/contact?topic=security");
  expect(screen.getByLabelText(/topic/i)).toHaveValue("security");
  fireEvent.click(screen.getByRole("button", { name: /send message/i }));
  const name = screen.getByLabelText(/^name/i);
  expect(name).toHaveAttribute("aria-invalid", "true");
  expect(name).toHaveFocus();
  expect(screen.getByText("Enter your name.")).toBeInTheDocument();
  expect(screen.getByText(/at least 10 characters/)).toBeInTheDocument();
});

test("contact form sends and confirms", async () => {
  global.fetch = jest.fn().mockResolvedValue({ ok: true, status: 201, json: async () => ({ ok: true }) });
  at(<Contact />, "/contact");
  fireEvent.change(screen.getByLabelText(/^name/i), { target: { value: "Maya" } });
  fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "maya@studio.example.com" } });
  fireEvent.change(screen.getByLabelText(/message/i), { target: { value: "We'd like to try it out." } });
  fireEvent.click(screen.getByRole("button", { name: /send message/i }));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(/thanks, maya/i));
  const [url, opts] = global.fetch.mock.calls[0];
  expect(url).toMatch(/\/public\/contact$/);
  expect(JSON.parse(opts.body)).toMatchObject({ topic: "access", email: "maya@studio.example.com", website: "" });
});

test("contact form says so when we're rate limited", async () => {
  global.fetch = jest.fn().mockResolvedValue({ ok: false, status: 429, json: async () => ({}) });
  at(<Contact />, "/contact");
  fireEvent.change(screen.getByLabelText(/^name/i), { target: { value: "Maya" } });
  fireEvent.change(screen.getByLabelText(/email/i), { target: { value: "maya@studio.example.com" } });
  fireEvent.change(screen.getByLabelText(/message/i), { target: { value: "We'd like to try it out." } });
  fireEvent.click(screen.getByRole("button", { name: /send message/i }));
  await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
});

test("pricing page shows no prices", () => {
  const { container } = at(<Pricing />, "/pricing");
  expect(container.textContent).not.toMatch(/\$\s?\d/);
  const hrefs = screen.getAllByRole("link").map(a => a.getAttribute("href"));
  expect(hrefs).toContain("/contact?topic=sales");
});

test("unknown pages get a 404 with a way home", () => {
  at(<NotFound />, "/nope");
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/no page here/i);
  expect(screen.getAllByRole("link", { name: /home page/i }).length).toBeGreaterThan(0);
});
