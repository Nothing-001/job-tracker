"""Drive a real browser with Playwright: open the application form, fill it per the plan, highlight what's left.

Never clicks submit. The only click it makes is on an "Apply" link/button to reach the form, and only when that
element isn't a form submit button. The browser stays open for you to review and submit; closing it ends the run.
"""

import json
import re
import time
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlsplit

from . import host_blocked
from .planner import FieldInfo, Plan, plan_fill

COLLECT_JS = r"""
() => {
  const out = [];
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const textOf = el => el ? clean(el.innerText || el.textContent) : '';
  const els = Array.from(document.querySelectorAll('input, textarea, select'));
  let i = 0;
  for (const el of els) {
    const tag = el.tagName.toLowerCase();
    let type = (el.getAttribute('type') || (tag === 'select' ? 'select' : tag === 'textarea' ? 'textarea' : 'text')).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image', 'search', 'password'].includes(type)) continue;
    const st = window.getComputedStyle(el);
    const visible = !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length) && st.visibility !== 'hidden' && st.display !== 'none';
    if (!visible && type !== 'file') continue;
    if (el.disabled) continue;
    let label = '';
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) label = textOf(l); }
    if (!label && el.getAttribute('aria-labelledby')) label = el.getAttribute('aria-labelledby').split(/\s+/).map(id => textOf(document.getElementById(id))).join(' ');
    if (!label) label = clean(el.getAttribute('aria-label'));
    const wrap = el.closest('label');
    if (!label && wrap) label = textOf(wrap);
    const box = el.closest('.application-question, .field, .form-group, .form-field, .question, fieldset, li');
    let question = '';
    if (box) { const q = box.querySelector('legend, .application-label, label, .label, .text'); if (q) question = textOf(q); }
    if (!label) label = question || clean(el.getAttribute('placeholder'));
    let optionLabel = '', group = null, options = [];
    if (type === 'radio' || type === 'checkbox') {
      optionLabel = label;
      group = el.name || null;
      const fs = el.closest('fieldset');
      const legend = fs ? textOf(fs.querySelector('legend')) : '';
      label = legend || (question && question !== optionLabel ? question : label);
    }
    if (tag === 'select') options = Array.from(el.options).map(o => clean(o.text));
    el.setAttribute('data-jt-idx', String(i));
    const required = el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label);
    const value = (type === 'checkbox' || type === 'radio') ? (el.checked ? 'checked' : '') : (type === 'file' ? '' : (el.value || ''));
    out.push({idx: i, tag, type, name: el.name || '', id: el.id || '', label: label.slice(0, 300), required, options, group, option_label: optionLabel, value});
    i++;
  }
  return out;
}
"""

BANNER_JS = r"""
(info) => {
  const old = document.getElementById('jt-banner'); if (old) old.remove();
  const d = document.createElement('div');
  d.id = 'jt-banner';
  d.style.cssText = 'position:fixed;z-index:2147483647;left:16px;right:16px;bottom:16px;background:#14161c;color:#fff;' +
    'padding:14px 18px;border-radius:12px;font:14px/1.45 system-ui,sans-serif;box-shadow:0 10px 30px rgba(0,0,0,.35)';
  const title = document.createElement('div');
  title.style.fontWeight = '600';
  title.textContent = 'Job Tracker filled ' + info.filled + ' field(s). Review everything, then click Submit yourself.';
  d.appendChild(title);
  if (info.needs.length) {
    const n = document.createElement('div');
    n.style.marginTop = '4px';
    n.textContent = 'Needs your input (outlined in orange): ' + info.needs.join(' · ');
    d.appendChild(n);
  }
  const x = document.createElement('button');
  x.textContent = '×'; x.type = 'button';
  x.style.cssText = 'position:absolute;top:6px;right:10px;background:none;border:0;color:#fff;font-size:20px;cursor:pointer';
  x.onclick = () => d.remove();
  d.appendChild(x);
  document.body.appendChild(d);
  for (const idx of info.needIdx) {
    const el = document.querySelector('[data-jt-idx="' + idx + '"]');
    if (el) { el.style.outline = '3px solid #f59e0b'; el.style.outlineOffset = '2px'; }
  }
}
"""

APPLY_TEXT = re.compile(r"^\s*(apply|apply now|apply for this (job|position|role)|i'?m interested)\s*$", re.I)


def collect(page) -> list[FieldInfo]:
    fields: list[FieldInfo] = []
    for fi, frame in enumerate(page.frames):
        try:
            raw = frame.evaluate(COLLECT_JS)
        except Exception:
            continue  # detached or inaccessible frame
        fields += [FieldInfo(frame=fi, **f) for f in raw]
    return fields


def _goto_form(page, url: str) -> None:
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    host = (urlsplit(page.url).hostname or "").lower()
    path = urlsplit(page.url).path.rstrip("/")
    if host.endswith("jobs.lever.co") and not path.endswith("/apply") and path.count("/") >= 2:
        page.goto(page.url.split("?")[0].rstrip("/") + "/apply", wait_until="domcontentloaded")
    elif host.endswith("ashbyhq.com") and not path.endswith("/application") and path.count("/") >= 2:
        page.goto(page.url.split("?")[0].rstrip("/") + "/application", wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    if len([f for f in collect(page) if f.type != "file"]) >= 3:
        return
    # Reach the form through an "Apply" link/button, never through anything that submits a form.
    for cand in page.get_by_role("link", name=APPLY_TEXT).all() + page.get_by_role("button", name=APPLY_TEXT).all():
        try:
            is_submit = cand.evaluate("el => (el.type === 'submit' && !!el.form) || el.closest('form') !== null && el.tagName === 'BUTTON' && el.type !== 'button'")
            if is_submit or not cand.is_visible():
                continue
            cand.click(timeout=5000)
            page.wait_for_load_state("domcontentloaded")
            page.wait_for_timeout(2000)
            return
        except Exception:
            continue


def apply_plan(page, plan: Plan) -> tuple[int, list[str]]:
    filled, failed = 0, []
    for a in plan.actions:
        try:
            loc = page.frames[a.frame].locator(f'[data-jt-idx="{a.idx}"]')
            if a.op == "fill":
                loc.fill(a.value, timeout=5000)
            elif a.op == "select":
                loc.select_option(label=a.value, timeout=5000)
            elif a.op == "check":
                loc.check(timeout=5000, force=True)
            elif a.op == "upload":
                loc.set_input_files(a.value, timeout=10000)
            filled += 1
        except Exception:
            failed.append(a.label)
    return filled, failed


def run(payload: dict, wait_for_close: bool = True) -> dict:
    from playwright.sync_api import sync_playwright  # imported lazily: only needed on the machine that autofills

    result: dict = {"ok": False, "filled": 0, "actions": [], "needs_input": [], "left_alone": [], "url": payload["url"], "error": None}
    result_path = Path(payload["result_path"])

    def save() -> None:
        result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    if host_blocked(urlsplit(payload["url"]).hostname):
        result["error"] = "This site doesn't allow automated form filling."
        save()
        return result
    with sync_playwright() as p:
        kwargs: dict = {"headless": bool(payload.get("headless")), "no_viewport": True, "args": payload.get("browser_args") or []}
        if payload.get("executable_path"):
            kwargs["executable_path"] = payload["executable_path"]
        elif payload.get("channel"):
            kwargs["channel"] = payload["channel"]
        ctx = p.chromium.launch_persistent_context(payload["profile_dir"], **kwargs)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            _goto_form(page, payload["url"])
            if host_blocked(urlsplit(page.url).hostname):
                raise RuntimeError("The link redirected to a site that doesn't allow automated form filling.")
            fields = collect(page)
            plan = plan_fill(fields, payload.get("profile", {}), payload.get("answers", []), payload.get("resume_pdf"), payload.get("cover_letter"))
            filled, failed = apply_plan(page, plan)
            need_idx = [f.idx for f in fields if (f.label in plan.needs_input or f.label in failed) and f.frame == 0]
            result.update(
                ok=True, filled=filled, url=page.url,
                actions=[{"field": a.label, "key": a.key, "op": a.op} for a in plan.actions if a.label not in failed],
                needs_input=plan.needs_input + failed, left_alone=plan.sensitive,
            )
            save()
            try:
                page.evaluate(BANNER_JS, {"filled": filled, "needs": (plan.needs_input + failed)[:12], "needIdx": need_idx})
            except Exception:
                pass
            if wait_for_close and not payload.get("headless"):
                while ctx.pages:
                    time.sleep(1)
        except Exception as e:
            result["error"] = str(e)[:500]
            save()
            if wait_for_close and not payload.get("headless"):
                while ctx.pages:  # leave the window for you even if something went wrong
                    time.sleep(1)
        finally:
            try:
                ctx.close()
            except Exception:
                pass
    return result


def plan_dict(plan: Plan) -> dict:
    return asdict(plan)
