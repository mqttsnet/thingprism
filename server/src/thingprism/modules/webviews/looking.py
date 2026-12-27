"""The one script that looks at an official page. It reads, it changes nothing.

It answers three questions: which page is this (without the query, where sign-in codes are), does it
show a sign-in button, does it show a field to write in; and, where a site shows the account's
quota, the few lines around it. It is the same for every site and written by us; a vendor only names
the wording of its quota. Nothing of a conversation is read: lines longer than a label are skipped.
"""

import json

LOOK = """(() => {
  const near = %(near)s;
  const seen = (e) => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    const shown = s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0';
    return shown && r.width > 1 && r.height > 1;
  };
  const says = /^(log ?in|sign ?in|sign in to .{1,30}|登录|登入|立即登录|登录\\/注册|注册\\/登录)$/i;
  const words = (e) => (e.innerText || e.getAttribute('aria-label') || '').trim();
  const all = (what, most) => [...document.querySelectorAll(what)].slice(0, most);
  const buttons = all('button, a, [role=button]', 2000);
  const fields = all('textarea, [contenteditable=true], [role=textbox]', 200);
  let lines = [];
  if (near) {
    const text = (document.body ? document.body.innerText : '').split('\\n').map((l) => l.trim());
    const short = text.filter((l) => l && l.length <= 90), match = new RegExp(near, 'i'), keep = new Set();
    short.forEach((l, i) => {
      if (match.test(l)) for (let j = Math.max(0, i - 6); j <= i + 1; j++) keep.add(j);
    });
    lines = [...keep].sort((a, b) => a - b).slice(0, 40).map((i) => short[i]).filter(Boolean);
  }
  return JSON.stringify({
    url: location.origin + location.pathname,
    sign_in_shown: buttons.some((e) => says.test(words(e)) && seen(e)),
    composer_shown: fields.some(seen),
    lines,
  });
})()"""


def script(near: str) -> str:
    return LOOK % {"near": json.dumps(near) if near else "null"}
