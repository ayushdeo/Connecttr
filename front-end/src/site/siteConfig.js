// Facts the public site and the legal drafts depend on. Anything null is not
// confirmed yet: pages show a visible "[to be confirmed]" marker instead of
// inventing a value. Fill these in (and have counsel review the legal pages)
// before launch. See docs/14-launch-readiness.md.
export const SITE = {
  name: "Connecttr",
  // Registered legal entity that operates the service, e.g. "Connecttr, Inc."
  legalName: null,
  // State/country of incorporation and governing law for the Terms
  jurisdiction: null,
  // Postal address for legal notices (also required in the privacy policy)
  postalAddress: null,
  // Monitored inboxes. The contact form works without these; they are shown
  // as alternatives once someone confirms they exist and are read.
  contactEmail: null,
  privacyEmail: null,
  securityEmail: null,
  // Date the legal drafts were last edited (update on every change)
  legalUpdated: "2026-12-17",
  // Access model while pricing is undecided
  access: "invite-only early access",
};

export const TBC = "[to be confirmed]";
export const fact = (v) => v || TBC;
