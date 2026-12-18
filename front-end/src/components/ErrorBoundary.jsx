import React from "react";
import { CrashPage } from "../site/StatusPages";

/** Catches render errors so a crash shows a calm page instead of a blank screen. */
export default class ErrorBoundary extends React.Component {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error, info) {
    // Stays in the browser console only; nothing is sent anywhere.
    console.error("Connecttr screen error", error, info?.componentStack);
  }

  render() {
    return this.state.failed ? <CrashPage /> : this.props.children;
  }
}
