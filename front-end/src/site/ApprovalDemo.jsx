import React, { useEffect, useRef, useState } from "react";

// The hero's centrepiece: the real approval step, with made-up emails. Approving or
// cancelling takes the top sheet off the pile; nothing leaves the page.

const FROM = "Maya Chen <maya@brightstudio.example>";
const EMAILS = [
  {
    to: "Raj Patel, Head of Marketing at Acme Robotics", site: "acmerobotics.example",
    subject: "Photos for the Acme launch in March",
    body: "Hi Raj,\n\nSaw that Acme is launching the new picker arm in March. We shoot product launches for hardware teams in LA, usually a one-day studio session plus on-site footage.\n\nWorth a 20-minute call to see if it fits your launch plan?\n\nMaya",
  },
  {
    to: "Elena Ruiz, Founder at Tidewater Coffee", site: "tidewatercoffee.example",
    subject: "Your new Long Beach roastery",
    body: "Hi Elena,\n\nCongratulations on the second roastery. New spaces only look brand new once, and we photograph food and drink openings around LA: the room, the team and the first week of service.\n\nCould I send you two examples from similar openings?\n\nMaya",
  },
  {
    to: "Sam Okafor, Brand Lead at Fieldnote Outdoors", site: "fieldnote.example",
    subject: "Trail photos for the spring catalog",
    body: "Hi Sam,\n\nYour spring line page still uses studio cut-outs for the packs. We shoot gear on location in the San Gabriels, and one day usually covers a full catalog section.\n\nWould it help to see a sample shot list for the packs?\n\nMaya",
  },
];

// Plays once per visit: an email lands on the pile, is approved and leaves, so the
// product explains itself before anyone clicks. Decorative; any interaction ends it.
const INTRO_KEY = "connecttr.heroIntro";
const INTRO_EMAIL = {
  to: "Ana Lopez, Marketing Lead at Northbeam", site: "northbeam.example",
  subject: "Photos for your April showroom opening",
  body: "Hi Ana,\n\nSaw that Northbeam is opening its first showroom in April. We photograph new spaces around LA, usually in a single morning before the doors open.\n\nWould it help to see a few recent openings?\n\nMaya",
};
const shouldPlayIntro = () => {
  try {
    return !sessionStorage.getItem(INTRO_KEY) && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch { return false; }
};

function Sheet({ email, index, body, children }) {
  return (
    <>
      <div className="flex items-center justify-between border-b rule px-5 py-3 text-[0.9rem]">
        <span className="font-semibold">Approval queue</span>
        {index >= 0 && <span className="muted">{index + 1} of {EMAILS.length}</span>}
      </div>
      <dl className="px-5 py-3 text-[0.92rem] border-b rule grid grid-cols-[4.25rem_1fr] gap-y-1 leading-snug">
        <dt className="muted">From</dt><dd className="break-words min-w-0">{FROM}</dd>
        <dt className="muted">To</dt><dd>{email.to}</dd>
        <dt className="muted">Subject</dt><dd className="font-semibold">{email.subject}</dd>
      </dl>
      <div className="px-5 pt-4 pb-4 flex-1 flex flex-col text-[0.97rem] leading-relaxed">
        {children || <p className="whitespace-pre-line">{body}</p>}
        <p className="mt-auto pt-4 text-[0.8rem] muted leading-snug">
          Bright Studio, 123 Main St, Los Angeles, CA 90012<br />
          We found your work address on {email.site}.<br />
          Not interested? Unsubscribe
        </p>
      </div>
    </>
  );
}

export default function ApprovalDemo() {
  const [index, setIndex] = useState(0);
  const [bodies, setBodies] = useState(() => EMAILS.map(e => e.body));
  const [editing, setEditing] = useState(false);
  const [gone, setGone] = useState(null); // the sheet on its way off the pile
  const [approved, setApproved] = useState(0);
  const [status, setStatus] = useState("");
  const [intro, setIntro] = useState(shouldPlayIntro);
  const again = useRef(null);
  const approve = useRef(null);
  const touched = useRef(false);
  const left = EMAILS.length - index;

  useEffect(() => {
    if (!intro) return undefined;
    try { sessionStorage.setItem(INTRO_KEY, "1"); } catch { /* private mode: it just plays again */ }
    const t = setTimeout(() => setIntro(false), 4000);
    return () => clearTimeout(t);
  }, [intro]);

  // keyboard users keep their place when the pile runs out or starts over
  useEffect(() => {
    if (!touched.current) return;
    if (left === 0) again.current?.focus({ preventScroll: true });
    else if (index === 0) approve.current?.focus({ preventScroll: true });
  }, [left, index]);

  useEffect(() => {
    if (!gone) return undefined;
    const t = setTimeout(() => setGone(null), 700);
    return () => clearTimeout(t);
  }, [gone]);

  const decide = (kind) => {
    touched.current = true;
    setGone({ kind, index });
    setEditing(false);
    if (kind === "approved") setApproved(n => n + 1);
    setStatus(`Email to ${EMAILS[index].to.split(",")[0]} ${kind}.`);
    setIndex(index + 1);
  };
  const restart = () => {
    setBodies(EMAILS.map(e => e.body)); setApproved(0); setStatus(""); setIndex(0);
  };

  return (
    <section aria-label="Try the approval queue with sample emails" className={intro ? "pile dealing" : "pile"}
      onPointerDown={() => setIntro(false)} onFocus={() => setIntro(false)}>
      {left > 2 && <div className="sheet sheet-back sheet-3" aria-hidden="true" />}
      {left > 1 && <div className="sheet sheet-back sheet-2" aria-hidden="true" />}

      {left > 0 ? (
        <div className="sheet sheet-top">
          <Sheet email={EMAILS[index]} index={index} body={bodies[index]}>
            {editing && (
              <textarea aria-label="Email text" autoFocus rows={9} value={bodies[index]}
                onChange={e => setBodies(b => b.map((t, i) => (i === index ? e.target.value : t)))} />
            )}
          </Sheet>
          <div className="flex flex-wrap gap-2 border-t rule px-5 py-3">
            <button ref={approve} type="button" className="btn btn-solid" onClick={() => decide("approved")}>Approve</button>
            <button type="button" className="btn btn-quiet" onClick={() => setEditing(v => !v)}>{editing ? "Done" : "Edit"}</button>
            <button type="button" className="btn btn-quiet" onClick={() => decide("cancelled")}>Cancel</button>
          </div>
        </div>
      ) : (
        <div className="sheet sheet-top sheet-done">
          <p className="serif text-[1.9rem] leading-tight">Queue clear.</p>
          <p className="muted mt-3 max-w-[24rem]">
            You approved {approved} of {EMAILS.length}. In Connecttr, approved emails go out from your own Gmail. Anything you don't approve stays put.
          </p>
          <button ref={again} type="button" className="btn btn-quiet mt-6" onClick={restart}>Start again</button>
        </div>
      )}

      {intro && (
        <div className="sheet sheet-gone visiting" aria-hidden="true">
          <Sheet email={INTRO_EMAIL} index={-1} body={INTRO_EMAIL.body} />
          <span className="stamp">Approved</span>
        </div>
      )}
      {gone && (
        <div key={gone.index} className={`sheet sheet-gone ${gone.kind}`} aria-hidden="true">
          <Sheet email={EMAILS[gone.index]} index={gone.index} body={bodies[gone.index]} />
          <span className="stamp">{gone.kind === "approved" ? "Approved" : "Cancelled"}</span>
        </div>
      )}
      <p role="status" className="sr-only">{status}</p>
    </section>
  );
}
