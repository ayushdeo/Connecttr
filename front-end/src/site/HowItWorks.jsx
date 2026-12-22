import React from "react";
import { Link } from "react-router-dom";

// One sale followed from start to finish. A single line runs through every step;
// each step shows the thing it produces and who does what.

const Row = ({ term, children }) => (
  <div className="flow-row"><dt>{term}</dt><dd>{children}</dd></div>
);

const Brief = () => (
  <div className="flow-card">
    <p className="flow-card-title">Your brief</p>
    <dl>
      <Row term="You offer">Launch and product photography</Row>
      <Row term="Who buys it">Marketing leads at hardware companies</Row>
      <Row term="Where">Los Angeles</Row>
    </dl>
  </div>
);

const COMPANIES = [
  ["Acme Robotics", 86, "Launching a new picker arm in March", true],
  ["Harbor Labs", 71, "Hiring its first brand manager", true],
  ["Pinecrest Supply", 34, "Resells other companies' products", false],
];
const Companies = () => (
  <div className="flow-card">
    <p className="flow-card-title">Companies found</p>
    <ul>
      {COMPANIES.map(([name, score, why, kept]) => (
        <li key={name} className={kept ? "flow-company" : "flow-company dropped"}>
          <span className="flow-score">{score}</span>
          <span className="min-w-0"><b>{name}</b><br /><span className="muted">{why}</span></span>
          <span className="flow-tag">{kept ? "Kept" : "Dropped"}</span>
        </li>
      ))}
    </ul>
  </div>
);

const Emails = () => (
  <div className="flow-stack">
    <div className="sheet flow-mail third"><b>Email 3</b><span className="muted">4 days later</span></div>
    <div className="sheet flow-mail second"><b>Email 2</b><span className="muted">3 days later</span></div>
    <div className="sheet flow-mail first">
      <span className="flex justify-between gap-4"><b>Email 1, to Raj at Acme</b><span className="font-semibold">Approved</span></span>
      <p className="mt-3">Saw that Acme is launching the new picker arm in March. We shoot product launches for hardware teams in LA.</p>
    </div>
  </div>
);

const Sending = () => (
  <div className="flow-card">
    <p className="flow-card-title">From maya@brightstudio.example</p>
    <ol className="flow-log">
      <li><b>Email 1 sent</b><span className="muted">Tuesday, 9:12</span></li>
      <li><b>Raj replied</b><span className="muted">Wednesday, 14:40</span></li>
      <li className="dropped"><b>Emails 2 and 3 stopped</b><span className="muted">Raj answered, so they never go out</span></li>
    </ol>
  </div>
);

const Reply = () => (
  <div className="flow-chat">
    <div className="flow-card"><p className="muted">Raj</p><p>Good timing. Could we talk next week?</p></div>
    <div className="sheet"><p className="muted">Your answer, already drafted</p><p>Happy to. Pick any time that suits you: cal.com/brightstudio</p></div>
    <div className="flow-card flow-meeting"><p className="serif">Thursday, 10:30</p><p className="muted">Meeting with Raj Patel, Acme Robotics</p></div>
  </div>
);

const STEPS = [
  {
    title: "Say what you sell", Art: Brief, art: "Example of a brief: what you offer, who buys it and where.",
    you: "Paste your website or a few lines about your services.",
    it: "Turns that into a brief: what you offer, who buys it, and what to search for. You can edit all of it.",
  },
  {
    title: "Pick the companies worth writing to", Art: Companies, art: "Example of three companies with scores and reasons. Two are kept, one is dropped.",
    it: "Searches the public web and scores each company against your brief, with its reason. It finds or guesses contact addresses, and marks the guessed ones.",
    you: "Keep or drop each one.",
  },
  {
    title: "Approve every email", Art: Emails, art: "Example of three short emails to one person. The first is approved; the others follow days later.",
    it: "Drafts up to three short emails for each person.",
    you: "Approve, edit or cancel them. Nothing is sent on its own.",
  },
  {
    title: "It goes out from your inbox", Art: Sending, art: "Example of a send log: the first email is sent, the person replies, and the remaining emails stop.",
    it: "Sends approved emails from your Gmail or Google Workspace, up to a daily limit. A reply, bounce or unsubscribe stops the rest.",
    you: "Nothing to do here.",
  },
  {
    title: "Answer, and meet", Art: Reply, art: "Example of a reply, a drafted answer with a booking link, and the meeting that follows.",
    it: "Sorts each reply and drafts an answer with your booking link. Meetings booked through Cal.com appear on your pipeline board.",
    you: "Check the answer, send it, and take the call.",
  },
];

export default function HowItWorks() {
  return (
    <section id="how-it-works" aria-labelledby="how-title" className="flow">
      <div className="wrap">
        <div className="flow-head">
          <h2 id="how-title" className="serif">How it works</h2>
          <p>Follow one company, from a line about your business to a meeting in your calendar.</p>
          <span className="flow-lead" aria-hidden="true" />
        </div>
        <ol className="flow-steps">
          {STEPS.map(({ title, you, it, Art, art }, i) => (
            <li key={title} className={i % 2 ? "flow-step flip" : "flow-step"}>
              <span className="flow-node" aria-hidden="true">{i + 1}</span>
              <div className="flow-text">
                <h3 className="serif">{title}</h3>
                <dl>
                  {(i === 0 ? [["You", you], ["Connecttr", it]] : [["Connecttr", it], ["You", you]]).map(([who, what]) => (
                    <Row key={who} term={who}>{what}</Row>
                  ))}
                </dl>
              </div>
              <div className={`flow-art art-${i + 1}`} role="img" aria-label={art}><Art /></div>
              {i < STEPS.length - 1 && (
                <svg className="flow-line" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                  <path d={i % 2 ? "M25 0 C25 62 75 38 75 100" : "M75 0 C75 62 25 38 25 100"} />
                </svg>
              )}
            </li>
          ))}
        </ol>
        {/* the line's last stop */}
        <div className="flow-end">
          <Link to="/contact?topic=access" className="btn btn-primary btn-lg">Request access</Link>
          <p>Early access is by invitation. Tell us what you sell.</p>
        </div>
      </div>
    </section>
  );
}
