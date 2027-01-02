import React, { useEffect, useState } from "react";
import { ArrowRight, Check } from "lucide-react";
import { api } from "../../api/apiClient";
import { C, FONT_BODY } from "../../tokens";

// The guide at the top of every Social page: it always says the one thing to do next. A new company is walked through four steps in
// order (brand, account, first post, approval); after that it keeps pointing at what needs them: posts to approve, or more to plan.
// Written for people of any age who have never used a tool like this: plain words, one button, large text, nothing to work out.

export const SETUP = [
  { id: "brand", page: "theme", title: "Create your brand", short: "Your brand",
    why: "Add your logo, your colours and what your business does. Every post we make for you will use them.",
    button: "Create my brand", here: "You are in the right place. Type your website address below and we fill most of this in for you, or add your logo by hand. Press Save when you are happy." },
  { id: "account", page: "accounts", title: "Connect a social account", short: "Your account",
    why: "Sign in to LinkedIn, Facebook, Instagram or another network, so your posts have somewhere to go. It takes about a minute.",
    button: "Connect an account", here: "You are in the right place. Choose a network below and sign in with your usual login for it. Nothing is posted without your say." },
  { id: "post", page: "assistant", title: "Make your first post", short: "First post",
    why: "Tell the AI Assistant what you want to post about, in your own words. It writes the post and draws the picture.",
    button: "Make my first post", here: "Type what you want to post about in the box at the bottom, for example “A post about our opening hours”, then press the arrow." },
  { id: "approve", page: "approvals", title: "Check and approve your post", short: "Approve",
    why: "Read the post, change anything you like, then approve it. Nothing goes out until you approve it.",
    button: "Check my post", here: "Read each post. Press Approve when you are happy with it, or change the words or the picture first." },
];

// Whether this company has set up its brand: null until the server has answered.
export function useBrandSaved() {
  const [saved, setSaved] = useState(null);
  useEffect(() => {
    let alive = true;
    const read = () => api.getBrandKit().then((d) => { if (alive) setSaved(Boolean(d && (d.saved || (d.kit && d.kit.logoUrl)))); }).catch(() => {});
    read();
    window.addEventListener("aivhub:brand-kit", read);
    return () => { alive = false; window.removeEventListener("aivhub:brand-kit", read); };
  }, []);
  return saved;
}

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// What the guide shows. facts: { brandSaved, connected, posts, waiting, approvedEver, upcoming, nextDate }.
// Setup: { mode: "setup", steps: [{...step, done}], current, number }. After setup: { mode: "next", title, why, button, page, calm }.
export function guideState(f) {
  const done = { brand: Boolean(f.brandSaved), account: Boolean(f.connected), post: f.posts > 0, approve: Boolean(f.approvedEver) };
  const steps = SETUP.map((s) => ({ ...s, done: done[s.id] }));
  const current = steps.find((s) => !s.done);
  if (current) return { mode: "setup", steps, current, number: steps.indexOf(current) + 1 };
  if (f.waiting > 0) {
    return { mode: "next", title: `${plural(f.waiting, "post")} ${f.waiting === 1 ? "is" : "are"} waiting for you`, page: "approvals", button: f.waiting === 1 ? "Check it now" : "Check them now",
      why: "Read, change anything you like, then approve. Nothing goes out until you approve it." };
  }
  if (!f.upcoming) {
    return { mode: "next", title: "Nothing is planned to go out next", page: "assistant", button: "Plan more posts",
      why: "Tell the AI Assistant what to post about, for example “3 posts for next week”." };
  }
  return { mode: "next", calm: true, title: "You are up to date", page: "insights", button: "See how posts did",
    why: f.nextDate ? `Your next post goes out on ${f.nextDate}. There is nothing you need to do now.` : "There is nothing you need to do now." };
}

// A brand new company with nothing set up: Social opens on Brand look instead of an empty calendar.
export const startsOnBrand = (f) => f.brandSaved === false && !f.connected && !f.posts;

const css = `
.sg{margin:12px 16px 0;border:1px solid ${C.border};border-radius:12px;background:${C.surface};font-family:${FONT_BODY};color:${C.ink};container-type:inline-size}
.sg-main{display:flex;gap:16px;align-items:center;flex-wrap:wrap;padding:12px 16px}.sg-main>div{flex:1 1 320px;min-width:0}
.sg-eye{font-size:12px;font-weight:500;color:${C.slate};margin-bottom:1px}
.sg-title{font-size:15px;font-weight:600;line-height:1.35;margin:0}.sg-why{font-size:13.5px;line-height:1.5;color:${C.slate};margin:2px 0 0;max-width:70ch}
.sg-go{min-height:38px;padding:0 16px;font-size:14px;gap:6px;white-space:nowrap}
.sg-steps{display:flex;gap:4px 18px;flex-wrap:wrap;list-style:none;margin:0;padding:9px 16px 10px;border-top:1px solid ${C.borderLight}}
.sg-step{all:unset;box-sizing:border-box;cursor:pointer;display:inline-flex;align-items:center;gap:7px;min-height:30px;font-size:13px;font-weight:400;color:${C.slate}}
.sg-step:hover{color:${C.ink}}.sg-step:focus-visible{outline:2px solid ${C.teal};outline-offset:3px;border-radius:6px}
.sg-step i{font-style:normal;width:20px;height:20px;border-radius:99px;display:grid;place-items:center;font-size:11.5px;font-weight:600;border:1px solid ${C.border};color:${C.slate}}
.sg-step[data-state=done] i{background:${C.tealSoft};border-color:${C.tealSoft};color:${C.teal}}
.sg-step[data-state=now]{color:${C.ink};font-weight:600}.sg-step[data-state=now] i{border-color:${C.teal};color:${C.teal}}
@container (max-width:520px){.sg-go{width:100%;justify-content:center}.sg-step span{display:none}.sg-step[data-state=now] span{display:inline}}
`;

// page: the Social page on screen ("theme", "accounts", "assistant", "approvals", "plan", ...). onGo(page) opens one.
export function SocialGuide({ facts, page, onGo }) {
  if (facts.brandSaved === null || !facts.ready) return null; // not known yet: say nothing rather than guess
  const g = guideState(facts);
  if (g.mode === "next") {
    return (
      <section className="sg" data-mode="next" data-calm={Boolean(g.calm)} aria-label="What to do next">
        <style>{css}</style>
        <div className="sg-main">
          <div>
            <div className="sg-eye">{g.calm ? "All done for now" : "What to do next"}</div>
            <h2 className="sg-title">{g.title}</h2>
            <p className="sg-why">{g.why}</p>
          </div>
          {page === g.page ? null : <button type="button" className={`ui-btn ${g.calm ? "ui-btn--secondary" : "ui-btn--primary"} sg-go`} onClick={() => onGo(g.page)}>{g.button} <ArrowRight size={15} aria-hidden="true" /></button>}
        </div>
      </section>
    );
  }
  const here = page === g.current.page;
  return (
    <section className="sg" data-mode="setup" aria-label="Getting started with Social">
      <style>{css}</style>
      <div className="sg-main">
        <div>
          <div className="sg-eye">Getting started · Step {g.number} of {g.steps.length}</div>
          <h2 className="sg-title">{g.current.title}</h2>
          <p className="sg-why">{here ? g.current.here : g.current.why}</p>
        </div>
        {here ? null : <button type="button" className="ui-btn ui-btn--primary sg-go" onClick={() => onGo(g.current.page)}>{g.current.button} <ArrowRight size={15} aria-hidden="true" /></button>}
      </div>
      <ol className="sg-steps">
        {g.steps.map((s, i) => {
          const state = s.done ? "done" : s === g.current ? "now" : "later";
          return (
            <li key={s.id}>
              <button type="button" className="sg-step" data-state={state} aria-current={state === "now" ? "step" : undefined} onClick={() => onGo(s.page)}
                title={s.done ? `Done: ${s.title}. Click to open it again.` : state === "now" ? `Do this now: ${s.title}` : `Later: ${s.title}`}>
                <i aria-hidden="true">{s.done ? <Check size={12} /> : i + 1}</i><span>{s.short}</span>
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
