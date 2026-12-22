import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import ApprovalDemo from "./ApprovalDemo";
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

test("the sample approval queue can be worked through and restarted", () => {
  render(<ApprovalDemo />);
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Email text"), { target: { value: "Hi Raj, shorter." } });
  fireEvent.click(screen.getByRole("button", { name: "Done" }));
  expect(screen.getByText("Hi Raj, shorter.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  expect(screen.getByRole("status")).toHaveTextContent("Email to Raj Patel approved.");
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  expect(screen.getByText(/You approved 2 of 3/)).toBeInTheDocument();
  const again = screen.getByRole("button", { name: "Start again" });
  expect(again).toHaveFocus();
  fireEvent.click(again);
  expect(screen.getByText("Photos for the Acme launch in March")).toBeInTheDocument();
});

describe("hero entrance", () => {
  const motion = (reduced) => { window.matchMedia = () => ({ matches: reduced }); };
  beforeEach(() => sessionStorage.clear());
  afterEach(() => { delete window.matchMedia; sessionStorage.clear(); });
  const intro = () => screen.queryByText("Photos for your April showroom opening");

  test("plays once per visit and gives way to the visitor", () => {
    motion(false);
    const first = render(<ApprovalDemo />);
    expect(intro()).toBeInTheDocument();
    fireEvent.pointerDown(screen.getByRole("button", { name: "Approve" }));
    expect(intro()).not.toBeInTheDocument();
    first.unmount();
    render(<ApprovalDemo />);
    expect(intro()).not.toBeInTheDocument();
  });

  test("is skipped for people who prefer reduced motion", () => {
    motion(true);
    render(<ApprovalDemo />);
    expect(intro()).not.toBeInTheDocument();
  });
});
