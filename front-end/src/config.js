// Backend base URL. REACT_APP_API_BASE wins; otherwise local dev talks to
// localhost and production builds talk to the Render backend.
const DEFAULT_API_BASE =
  process.env.NODE_ENV === "development" ? "http://localhost:8000" : "https://connecttr.onrender.com";

export const API_BASE = (process.env.REACT_APP_API_BASE || DEFAULT_API_BASE).replace(/\/+$/, "");

export const API_BASE_URL = API_BASE;
export const API = API_BASE;
