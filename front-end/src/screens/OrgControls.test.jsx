import React from "react";
import { act } from "react";
import { createRoot } from "react-dom/client";
import OrgControls from "./OrgControls";
import api from "../utils/api";

jest.mock("../utils/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() } }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const STATUS = {
  name: "Bright Studio", sending_paused: null, delete_after: null, deletion_grace_days: 7, prospect_retention_days: 365,
  limits: { sends: { used: 12, limit: 200 }, discoveries: { used: 1, limit: 10 }, ai: { used: 0, limit: 500 } },
};
let box, root;
const show = async (status, role) => {
  api.get.mockResolvedValue({ data: { ...STATUS, ...status } });
  await act(async () => { root.render(<OrgControls role={role} />); });
};
const button = text => [...box.querySelectorAll("button")].find(b => b.textContent.includes(text));
const type = (el, value) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});

beforeEach(() => { box = document.body.appendChild(document.createElement("div")); root = createRoot(box); });
afterEach(async () => { await act(async () => root.unmount()); box.remove(); jest.clearAllMocks(); });

test("deleting needs the exact organization name", async () => {
  await show({}, "owner");
  expect(box.textContent).toContain("12 of 200");
  await act(async () => button("Delete this organization").click());
  expect(button("Schedule deletion").disabled).toBe(true);
  await type(box.querySelector("#oc-confirm"), "Bright Studio");
  api.post.mockResolvedValue({ data: { ...STATUS, delete_after: "2027-01-05T00:00:00Z" } });
  await act(async () => button("Schedule deletion").click());
  expect(api.post).toHaveBeenCalledWith("/orgs/deletion", { confirm_name: "Bright Studio" });
  expect(box.textContent).toContain("will be deleted on");
  expect(button("Keep the organization")).toBeTruthy();
});

test("admins see a pause reason but can't delete", async () => {
  await show({ sending_paused: { at: "2026-12-20T00:00:00Z", reason: "5 of 40 emails bounced.", automatic: true } }, "admin");
  expect(box.textContent).toContain("5 of 40 emails bounced.");
  expect(button("Resume cold email")).toBeTruthy();
  expect(button("Delete this organization")).toBeUndefined();
});
