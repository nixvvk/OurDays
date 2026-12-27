#!/usr/bin/env python3
"""Check the Our Days static website (gh-pages) for links, mobile loading,
accessibility, English/Ukrainian completeness, privacy, and llms.txt alignment
with docs/Agent-setup.md on main.

Standard library only. Run from the gh-pages checkout root:
  python3 scripts/check-site.py
  python3 scripts/check-site.py --online
  python3 scripts/check-site.py --agent-setup /path/to/docs/Agent-setup.md
"""
from __future__ import annotations

import argparse
import json
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import struct
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
HOME = ("index.html", "uk.html")
FEATURES = ("features.html", "features-uk.html")
PAGES = HOME + FEATURES
# Release notes: same structure, accessibility and EN/UK checks, but they name
# past and upcoming versions, so the guide-text and version checks skip them.
NOTES = ("notes.html", "notes-uk.html")
# The privacy policy: checked like the notes, and it needs the date from which it is valid.
POLICY = ("privacy.html", "privacy-uk.html")
TEXTS = NOTES + POLICY
ALLOWED_HOSTS = {"github.com", "raw.githubusercontent.com", "ourdays.dev",
                 # The privacy policy links to the policies of the services that setup downloads from,
                 # and Get started links directly to supported Python downloads.
                 "docs.github.com", "huggingface.co", "policies.python.org", "www.python.org", "www.docker.com"}
# Follow links in the footer: plain links to the project's own accounts, never loaded by the page.
FOLLOW_HOSTS = {"x.com", "mastodon.social"}
MAX_IMAGE_BYTES = 200 * 1024
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}
TRACKING_PATTERNS = (
    "google-analytics", "googletagmanager", "gtag(", "plausible.io",
    "umami.", "mixpanel", "segment.com", "fonts.googleapis.com",
    "cdnjs.cloudflare.com", "unpkg.com", "jsdelivr.net",
)
PENDING_MAC_SHA256 = "REPLACE_WITH_PREVIEW_6_MAC_DMG_SHA256"


def image_dimensions(path: Path) -> tuple[int, int]:
    """Read pixel dimensions from PNG, JPEG, or WebP headers without Pillow."""
    data = path.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L" and len(data) >= 25:
            bits = struct.unpack("<I", data[21:25])[0]
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            while i < len(data) and data[i] == 0xFF:
                i += 1
            if i >= len(data):
                break
            marker = data[i]
            i += 1
            if marker in (0xD8, 0xD9, 0x01) or 0xD0 <= marker <= 0xD7:
                continue
            if i + 2 > len(data):
                break
            seg_len = struct.unpack(">H", data[i:i + 2])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[i + 3:i + 7])
                return w, h
            i += seg_len
    raise ValueError(f"Unsupported or unreadable image header: {path}")


class SiteHTMLParser(HTMLParser):
    def __init__(self, filename: str) -> None:
        super().__init__(convert_charrefs=True)
        self.filename = filename
        self.stack: list[tuple[str, int]] = []
        self.nesting_errors: list[str] = []
        self.ids: list[str] = []
        self.elements: list[dict] = []
        self.text_by_tag: dict[str, list[str]] = {}
        self.text_by_id: dict[str, str] = {}
        self._capture_stack: list[tuple[str, str | None, list[str]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        line = self.getpos()[0]
        attr_map = {k.lower(): ("" if v is None else v) for k, v in attrs}
        parent = self.stack[-1][0] if self.stack else None
        ancestors = [t for t, _ in self.stack]
        rec = {
            "tag": tag,
            "attrs": attr_map,
            "line": line,
            "parent": parent,
            "ancestors": ancestors,
        }
        self.elements.append(rec)
        if "id" in attr_map:
            self.ids.append(attr_map["id"])
        if tag not in VOID_TAGS:
            self.stack.append((tag, line))
            if tag in ("title", "h1", "h2", "h3", "summary", "blockquote", "a", "button"):
                self._capture_stack.append((tag, attr_map.get("id"), []))

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_TAGS:
            return
        line = self.getpos()[0]
        if not self.stack:
            self.nesting_errors.append(f"{self.filename}:{line}: stray </{tag}>")
            return
        top_tag, top_line = self.stack[-1]
        if top_tag != tag:
            self.nesting_errors.append(
                f"{self.filename}:{line}: expected </{top_tag}> (opened at line {top_line}), got </{tag}>"
            )
            # Recover if tag is further down stack
            for idx in range(len(self.stack) - 1, -1, -1):
                if self.stack[idx][0] == tag:
                    del self.stack[idx:]
                    break
            return
        self.stack.pop()
        if self._capture_stack and self._capture_stack[-1][0] == tag:
            ctag, cid, chunks = self._capture_stack.pop()
            text = " ".join("".join(chunks).split())
            self.text_by_tag.setdefault(ctag, []).append(text)
            if cid:
                self.text_by_id[cid] = text

    def handle_data(self, data: str) -> None:
        for _, _, chunks in self._capture_stack:
            chunks.append(data)

    def close(self) -> None:
        super().close()
        for tag, line in self.stack:
            self.nesting_errors.append(f"{self.filename}:{line}: unclosed <{tag}>")


def parse_page(path: Path) -> SiteHTMLParser:
    parser = SiteHTMLParser(path.name)
    parser.feed(path.read_text(encoding="utf-8"))
    parser.close()
    return parser


def rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = rel_luminance(fg), rel_luminance(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def load_agent_setup(explicit_path: str | None) -> tuple[str | None, str]:
    if explicit_path:
        p = Path(explicit_path)
        return p.read_text(encoding="utf-8"), str(p)
    for ref in ("origin/main:docs/Agent-setup.md", "main:docs/Agent-setup.md"):
        try:
            out = subprocess.check_output(
                ["git", "-C", str(ROOT), "show", ref],
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
            )
            if out.strip():
                return out, f"git:{ref}"
        except (OSError, subprocess.CalledProcessError):
            pass
    return None, ""


def probe_url(url: str) -> tuple[int | None, str]:
    headers = {"User-Agent": "OurDays-site-check/1"}
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return resp.status, ""
        except urllib.error.HTTPError as exc:
            if method == "HEAD" and exc.code in (403, 405):
                continue
            return exc.code, str(exc)
        except Exception as exc:
            return None, str(exc)
    return None, "unreached"


def check_search() -> list[str]:
    """What search engines and assistants read: the site map, and the facts about the app with the version of the downloads."""
    errors = []
    listed = re.findall(r"<loc>https://ourdays\.dev/([^<]*)</loc>", (ROOT / "sitemap.xml").read_text(encoding="utf-8"))
    if sorted(page or "index.html" for page in listed) != sorted(PAGES + TEXTS):
        errors.append(f"sitemap.xml: lists {sorted(listed)}, not the pages of the site")
    if "Sitemap: https://ourdays.dev/sitemap.xml" not in (ROOT / "robots.txt").read_text(encoding="utf-8"):
        errors.append("robots.txt: does not name the site map")
    version = re.search(r"target v([\w.-]+\w)", (ROOT / "llms.txt").read_text(encoding="utf-8"))
    for page in HOME:
        text = (ROOT / page).read_text(encoding="utf-8")
        found = re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)
        try:
            app = json.loads(found[1])
        except (TypeError, ValueError):
            errors.append(f"{page}: the facts about the app (JSON-LD) are missing or cannot be read")
            continue
        if not version or app.get("softwareVersion") != version[1]:
            errors.append(f"{page}: JSON-LD names version {app.get('softwareVersion')}, llms.txt {version and version[1]}")
    return errors


def check_site(
    online: bool = False,
    agent_setup_path: str | None = None,
    allow_pending_checksum: bool = False,
) -> list[str]:
    errors: list[str] = []
    parsed: dict[str, SiteHTMLParser] = {}
    external_urls: set[str] = set()
    referenced_images: set[Path] = set()
    release = "v0.1.0-preview.6"
    mac = release
    windows = "v0.1.0-preview.4.4"  # until the next Windows app is in the Microsoft Store
    label = "Preview " + release.split("-preview.")[-1]

    for page_name in PAGES + TEXTS:
        page_path = ROOT / page_name
        if not page_path.is_file():
            errors.append(f"Missing page: {page_name}")
            continue
        p = parse_page(page_path)
        parsed[page_name] = p
        errors.extend(p.nesting_errors)

        # Duplicate IDs
        seen_ids: set[str] = set()
        for elem_id in p.ids:
            if elem_id in seen_ids:
                errors.append(f"{page_name}: duplicate id={elem_id!r}")
            seen_ids.add(elem_id)

        # Check landmarks, h1, skip link, buttons, sections, links, images, video
        html_elems = [e for e in p.elements if e["tag"] == "html"]
        expected_lang = "en" if page_name in (HOME[0], FEATURES[0], NOTES[0], POLICY[0]) else "uk"
        if not html_elems or html_elems[0]["attrs"].get("lang") != expected_lang:
            errors.append(f"{page_name}: <html lang> must be {expected_lang!r}")

        for landmark in ("header", "nav", "main", "footer"):
            if not any(e["tag"] == landmark for e in p.elements):
                errors.append(f"{page_name}: missing <{landmark}> landmark")

        main_elems = [e for e in p.elements if e["tag"] == "main"]
        if not main_elems or main_elems[0]["attrs"].get("id") != "main":
            errors.append(f"{page_name}: <main> must have id='main'")

        skip_links = [
            e for e in p.elements
            if e["tag"] == "a" and "skip-link" in e["attrs"].get("class", "").split()
        ]
        if not skip_links or skip_links[0]["attrs"].get("href") != "#main":
            errors.append(f"{page_name}: missing .skip-link targeting #main")

        navs = [e for e in p.elements if e["tag"] == "nav"]
        for nav in navs:
            if not (nav["attrs"].get("aria-label") or nav["attrs"].get("aria-labelledby")):
                errors.append(f"{page_name}:{nav['line']}: <nav> missing aria-label")

        h1s = [e for e in p.elements if e["tag"] == "h1"]
        if len(h1s) != 1:
            errors.append(f"{page_name}: expected 1 <h1>, found {len(h1s)}")

        for sec in (e for e in p.elements if e["tag"] == "section"):
            al = sec["attrs"].get("aria-label")
            alb = sec["attrs"].get("aria-labelledby")
            if not (al or alb):
                errors.append(f"{page_name}:{sec['line']}: <section> missing aria-label/aria-labelledby")
            elif alb and alb not in seen_ids:
                errors.append(f"{page_name}:{sec['line']}: aria-labelledby={alb!r} not found")

        for btn in (e for e in p.elements if e["tag"] == "button"):
            in_dialog_form = "form" in btn["ancestors"] and "dialog" in btn["ancestors"]
            if not in_dialog_form and btn["attrs"].get("type") != "button":
                errors.append(f"{page_name}:{btn['line']}: <button> missing type='button'")

        for vid in (e for e in p.elements if e["tag"] == "video"):
            if vid["attrs"].get("preload") != "none":
                errors.append(f"{page_name}:{vid['line']}: <video> should use preload='none' for mobile speed")

        # Links, assets, images
        for elem in p.elements:
            attrs = elem["attrs"]
            for attr_name in ("href", "src", "poster"):
                val = attrs.get(attr_name)
                if not val:
                    continue
                if val.startswith("#"):
                    frag = val[1:]
                    if frag and frag not in seen_ids:
                        errors.append(f"{page_name}:{elem['line']}: broken fragment {val!r}")
                elif val.startswith(("http://", "https://")):
                    if val.startswith("http://"):
                        errors.append(f"{page_name}:{elem['line']}: insecure HTTP URL {val!r}")
                    host = urllib.parse.urlparse(val).hostname or ""
                    if host in FOLLOW_HOSTS and attr_name == "href" and "footer" in elem["ancestors"]:
                        continue
                    if host not in ALLOWED_HOSTS:
                        errors.append(f"{page_name}:{elem['line']}: disallowed external host {host!r} in {val!r}")
                    external_urls.add(val)
                else:
                    clean = val.split("#", 1)[0].split("?", 1)[0].lstrip("/")
                    if clean in ("", ".", "./"):
                        clean = "index.html"
                    elif clean.endswith("/"):
                        clean += "index.html"
                    target = (ROOT / clean).resolve()
                    if clean in ("demo/index.html", "demo/uk.html") and not (ROOT / "demo").is_dir():
                        # /demo/ is published from its own draft PR once the owner approves it.
                        continue
                    if not target.is_file():
                        errors.append(f"{page_name}:{elem['line']}: missing local asset {val!r}")
                    elif elem["tag"] == "img":
                        referenced_images.add(target)

            if elem["tag"] == "img":
                if "alt" not in attrs:
                    errors.append(f"{page_name}:{elem['line']}: <img> missing alt attribute")
                src = attrs.get("src", "")
                w_str, h_str = attrs.get("width", ""), attrs.get("height", "")
                if not (w_str.isdigit() and h_str.isdigit()):
                    errors.append(f"{page_name}:{elem['line']}: <img> {src!r} missing integer width/height")
                else:
                    img_path = (ROOT / src.split("?", 1)[0].lstrip("/")).resolve()
                    if img_path.is_file():
                        rw, rh = image_dimensions(img_path)
                        attr_ratio = int(w_str) / int(h_str)
                        real_ratio = rw / rh
                        if abs(attr_ratio - real_ratio) / real_ratio > 0.15:
                            errors.append(
                                f"{page_name}:{elem['line']}: <img> {src!r} aspect ratio {w_str}x{h_str} "
                                f"does not match file {rw}x{rh}"
                            )
                # Below-the-fold images should be lazy-loaded (hero poster & brand icon excluded)
                in_header_or_footer = "header" in elem["ancestors"] or "footer" in elem["ancestors"]
                is_hero = attrs.get("fetchpriority") == "high"
                if not in_header_or_footer and not is_hero and attrs.get("loading") != "lazy":
                    errors.append(f"{page_name}:{elem['line']}: below-the-fold <img> {src!r} missing loading='lazy'")

        # Privacy & no unmerged release versions
        raw_html = page_path.read_text(encoding="utf-8")
        low = raw_html.lower()
        for pat in TRACKING_PATTERNS:
            if pat in low:
                errors.append(f"{page_name}: disallowed third-party/tracking reference {pat!r}")
        # Mastodon shows ourdays.dev as verified only while the footer link carries rel="me".
        if not re.search(r'<a href="https://mastodon\.social/@ourdays" rel="me noopener"', raw_html):
            errors.append(f"{page_name}: footer needs the Mastodon link with rel=\"me noopener\"")
        uk = expected_lang == "uk"
        if uk and re.search(r"попередн[^ ]* версі", low):
            errors.append(f"{page_name}: use тестова версія for the current preview")
        if page_name in TEXTS:
            if not any(e["tag"] == "time" and e["attrs"].get("datetime") for e in p.elements):
                errors.append(f"{page_name}: needs a <time datetime>")
            continue
        if page_name in HOME:
            setup = raw_html.partition('id="import-apps"')[2].partition('class="downloads"')[0]
            if not all(word in setup for word in ("Git", "Python 3.12–3.14", label)):
                errors.append(f"{page_name}: missing album requirements beside downloads")
            terms = ("Під’єднатися" if uk else "Connect",
                     "Необов’язкові застосунки для імпорту" if uk else "Optional importers")
            first = raw_html.split('id="new-album"')[-1].split('id="join-album"')[0]
            if 'href="#import-apps"' not in first:
                errors.append(f"{page_name}: missing download link for new families")
            intro = raw_html.split('id="headline"')[0].split('<main')[-1]
            if any(word not in intro for word in ("MIT", label, "Linux", "Windows", "Mac")):
                errors.append(f"{page_name}: missing preview or host details in intro")
        else:
            terms = ("Правила" if uk else "Rules", label, "Surprise me",
                     "Вибрати папку з фото…" if uk else "Choose photo folder…",
                     "Перевірити зміни…" if uk else "Check for changes…",
                     "Створити всіх як нових учасників" if uk else "Create all as new members")
        for term in (*terms, "Створити нового учасника" if uk else "Create new member"):
            if term not in raw_html:
                errors.append(f"{page_name}: missing guide text {term}")
        for version in re.findall(r"v[0-9.]+-preview[.][0-9.]+", raw_html):
            if version not in (release, mac, windows):
                errors.append(f"{page_name}: unexpected preview version {version}")
        for term in ("Tesseract", "--https"):
            if term not in raw_html:
                errors.append(f"{page_name}: missing setup detail {term}")
        if page_name in HOME:
            notes = f"https://github.com/nixvvk/OurDays/releases/tag/{release}"
            if not any(el["attrs"].get("href") == notes for el in p.elements):
                errors.append(f"{page_name}: missing release notes for {release}")
            for asset in ("OurDays-macOS-arm64.dmg", "OurDays-Windows-x64.zip", "SHA256SUMS.txt"):
                of = windows if "Windows" in asset else mac
                url = f"https://github.com/nixvvk/OurDays/releases/download/{of}/{asset}"
                if not any(el["attrs"].get("href") == url for el in p.elements):
                    errors.append(f"{page_name}: missing {asset} for {of}")
            if "&lt;version&gt;" in raw_html or "<version>" in raw_html:
                errors.append(f"{page_name}: command still contains <version> placeholder")
            sha_match = re.search(r'id="mac-sha256">([^<]+)</code>', raw_html)
            if not sha_match:
                errors.append(f"{page_name}: missing #mac-sha256 checksum element in #install")
            else:
                sha_val = sha_match.group(1).strip()
                if sha_val == PENDING_MAC_SHA256:
                    if not allow_pending_checksum:
                        errors.append(
                            f"{page_name}: Mac DMG SHA-256 placeholder ({PENDING_MAC_SHA256}) "
                            "must be replaced before release"
                        )
                elif not re.fullmatch(r"[0-9a-fA-F]{64}", sha_val):
                    errors.append(f"{page_name}: #mac-sha256 must be a 64-character hex SHA-256 (got {sha_val!r})")

    # JS checks (local assets, lazy loading, no third-party/tracking)
    for js_name in ("trip.js", "tv-demo.js", "story.js", "assistant.js", "language.js"):
        js_path = ROOT / js_name
        if not js_path.is_file():
            errors.append(f"Missing script: {js_name}")
            continue
        js = js_path.read_text(encoding="utf-8")
        low = js.lower()
        for pat in TRACKING_PATTERNS:
            if pat in low:
                errors.append(f"{js_name}: disallowed third-party/tracking reference {pat!r}")
        for img_id in re.findall(r"['\"](coffee|ice|ride|shell|tiles|spin|family|maya)['\"]", js):
            p_img = ROOT / "trip" / f"{img_id}.jpg"
            if not p_img.is_file():
                errors.append(f"{js_name}: missing trip/{img_id}.jpg")
            else:
                referenced_images.add(p_img.resolve())
        if js_name in ("trip.js", "tv-demo.js") and "lazy" not in js:
            errors.append(f"{js_name}: dynamically created images should use loading='lazy'")

    burst = ROOT / "trip/burst.webp"
    if not burst.is_file():
        errors.append("Missing trip/burst.webp")
    else:
        referenced_images.add(burst)
        w, h = image_dimensions(burst)
        if w % 4 or h % 3 or w // 4 != h // 3:
            errors.append("The example needs four by three square frames")

    # Image file size budget
    for img_path in sorted(referenced_images):
        size = img_path.stat().st_size
        if size > MAX_IMAGE_BYTES:
            errors.append(
                f"{img_path.relative_to(ROOT)}: {size} bytes exceeds {MAX_IMAGE_BYTES} byte mobile image budget"
            )

    # CSS checks (focus-visible, reduced motion, skip-link, WCAG AA contrasts, no external URLs)
    css_path = ROOT / "style.css"
    if not css_path.is_file():
        errors.append("Missing style.css")
    else:
        css = css_path.read_text(encoding="utf-8")
        if ":focus-visible" not in css:
            errors.append("style.css: missing :focus-visible rules")
        if "prefers-reduced-motion" not in css:
            errors.append("style.css: missing prefers-reduced-motion media query")
        if ".skip-link" not in css:
            errors.append("style.css: missing .skip-link styles")
        if re.search(r"url\(\s*['\"]?https?://", css, re.IGNORECASE):
            errors.append("style.css: must not load external URLs")
        for label, fg, bg in (
            ("ink on paper", "#143e37", "#fcfaf4"),
            ("text on paper", "#435952", "#fcfaf4"),
            ("kicker on paper", "#a84a29", "#fcfaf4"),
            ("kicker on start", "#a84a29", "#f4ebdf"),
            ("small on start", "#556b64", "#f4ebdf"),
            ("living text", "#d8e6db", "#102e28"),
            ("living accent", "#ffcb83", "#102e28"),
            ("remote play", "#1c312b", "#ffcb83"),
        ):
            r = contrast_ratio(fg, bg)
            if r < 4.5:
                errors.append(f"style.css: contrast {label} ({fg} on {bg}) is {r:.2f}:1 (< 4.5:1)")

    # EN / UK parity checks
    for english, ukrainian in (HOME, FEATURES, NOTES, POLICY):
        if english not in parsed or ukrainian not in parsed:
            continue
        en, uk = parsed[english], parsed[ukrainian]
        if set(en.ids) != set(uk.ids):
            errors.append(
                f"EN/UK id mismatch: only in en={sorted(set(en.ids) - set(uk.ids))}, "
                f"only in uk={sorted(set(uk.ids) - set(en.ids))}"
            )
        en_details = sum(1 for e in en.elements if e["tag"] == "details")
        uk_details = sum(1 for e in uk.elements if e["tag"] == "details")
        if en_details != uk_details:
            errors.append(f"EN/UK <details> count mismatch: en={en_details}, uk={uk_details}")
        for tag in ("title", "h1", "h2", "h3", "summary"):
            en_texts = set(en.text_by_tag.get(tag, []))
            uk_texts = set(uk.text_by_tag.get(tag, []))
            overlap = {t for t in (en_texts & uk_texts) if len(t) > 4}
            if overlap:
                errors.append(f"{ukrainian}: untranslated <{tag}> matching {english}: {sorted(overlap)}")
        uk_llms_links = [
            e for e in uk.elements
            if e["tag"] == "link" and e["attrs"].get("href") == "/llms.txt"
        ]
        if not uk_llms_links or not re.search(r"[А-Яа-яІіЇїЄєҐґ]", uk_llms_links[0]["attrs"].get("title", "")):
            errors.append(f"{ukrainian}: <link rel='alternate' href='/llms.txt'> title should be in Ukrainian")
        if english != HOME[0]:
            continue
        if not re.search(r"[А-Яа-яІіЇїЄєҐґ]", uk.text_by_id.get("setup-prompt", "")):
            errors.append("uk.html: #setup-prompt should be in Ukrainian")
        for page_name in HOME:
            prompt = parsed[page_name].text_by_id.get("setup-prompt", "")
            if "https://ourdays.dev/llms.txt" not in prompt:
                errors.append(f"{page_name}: #setup-prompt missing https://ourdays.dev/llms.txt")
        sha_vals = {
            page_name: (re.search(r'id="mac-sha256">([^<]+)</code>', (ROOT / page_name).read_text(encoding="utf-8")) or [None, ""])[1].strip()
            for page_name in HOME
        }
        if len(set(sha_vals.values())) > 1:
            errors.append(f"EN/UK #mac-sha256 mismatch: {sha_vals}")

    for name, page in parsed.items():
        for element in page.elements:
            href = element["attrs"].get("href", "")
            link = urllib.parse.urlsplit(href)
            if link.netloc or not link.path or not link.fragment:
                continue
            target = "index.html" if link.path == "./" else link.path
            if target in parsed and link.fragment not in parsed[target].ids:
                errors.append(f"{name}: broken link {href!r}")

    # WebVTT caption parity
    vtt_counts = {}
    for vtt_name in ("cascais.vtt", "cascais.uk.vtt"):
        vtt_path = ROOT / vtt_name
        if not vtt_path.is_file():
            errors.append(f"Missing captions file: {vtt_name}")
            continue
        vtt_text = vtt_path.read_text(encoding="utf-8")
        if not vtt_text.startswith("WEBVTT"):
            errors.append(f"{vtt_name}: missing WEBVTT header")
        vtt_counts[vtt_name] = len(re.findall(r"-->", vtt_text))
    if len(vtt_counts) == 2 and vtt_counts["cascais.vtt"] != vtt_counts["cascais.uk.vtt"]:
        errors.append(f"Caption cue count mismatch: {vtt_counts}")

    # llms.txt & Agent-setup.md alignment
    llms_path = ROOT / "llms.txt"
    if not llms_path.is_file():
        errors.append("Missing llms.txt")
    else:
        llms = llms_path.read_text(encoding="utf-8")
        for m in re.findall(r"https?://[^\s)\"<>]+", llms):
            url = m.rstrip(".,;")
            host = urllib.parse.urlparse(url).hostname or ""
            if host not in ALLOWED_HOSTS:
                errors.append(f"llms.txt: disallowed host {host!r} in {url!r}")
            external_urls.add(url)
        required_llms = (
            release,
            "https://raw.githubusercontent.com/nixvvk/OurDays/main/docs/Agent-setup.md",
            "https://raw.githubusercontent.com/nixvvk/OurDays/main/AGENTS.md",
            "https://github.com/nixvvk/OurDays/blob/main/album/SETUP.md",
            "https://raw.githubusercontent.com/nixvvk/OurDays/main/scripts/check-install.py",
            "https://github.com/nixvvk/OurDays/blob/main/tv/README.md",
            "https://github.com/nixvvk/OurDays/blob/main/docs/guides/build-a-tv-app.md",
            "https://github.com/nixvvk/OurDays/blob/main/album/dist/known-limits.txt",
            "https://ourdays.dev/#downloads",
            "scripts/try-demo.py --install",
            "--check",
            "--port 8872",
            "--https",
            "/tv.html",
            "no port forwarding",
            "verified, still untested and needs the owner",
        )
        for token in required_llms:
            if token not in llms:
                errors.append(f"llms.txt: missing expected reference {token!r}")

        agent_setup, source_label = load_agent_setup(agent_setup_path)
        if agent_setup is not None:
            for shared in (
                "scripts/try-demo.py --install",
                "--port 8872",
                "--check",
                "scripts/check-install.py",
                "album/SETUP.md",
                "--https",
                "/tv.html",
                "TV-platforms.md",
                "tv/README.md",
                "port forwarding",
                "still untested",
                "needs the owner",
            ):
                if shared not in agent_setup:
                    errors.append(
                        f"Agent-setup drift ({source_label}): {shared!r} not found in docs/Agent-setup.md"
                    )
            print(f"Verified llms.txt against docs/Agent-setup.md ({source_label}).")
        else:
            print("Note: docs/Agent-setup.md not found locally; skipped cross-branch comparison (pass --agent-setup).")

    errors += check_search()

    # Verify every local page and referenced file answers HTTP 200 over loopback
    local_paths = {
        "", *PAGES, *TEXTS, "llms.txt", "feed.xml", "style.css",
        "trip.js", "tv-demo.js", "story.js", "assistant.js", "language.js",
        "cascais.vtt", "cascais.uk.vtt", "icon.png", "cascais.mp4",
        "robots.txt", "sitemap.xml", "favicon.ico", "404.html",
    }
    for img_path in referenced_images:
        local_paths.add(img_path.relative_to(ROOT).as_posix())

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

    handler = partial(QuietHandler, directory=str(ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}/"
        for rel in sorted(local_paths):
            method = "HEAD" if rel.endswith(".mp4") else "GET"
            req = urllib.request.Request(base + rel, method=method)
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    if resp.status != 200:
                        errors.append(f"Local HTTP check failed ({resp.status}): /{rel}")
                    elif method == "GET" and len(resp.read()) == 0:
                        errors.append(f"Local HTTP check returned empty body: /{rel}")
            except Exception as exc:
                errors.append(f"Local HTTP check error for /{rel}: {exc}")
    finally:
        server.shutdown()
        server.server_close()

    # Optional online link check
    if online:
        for url in sorted(external_urls):
            if urllib.parse.urlparse(url).hostname == "ourdays.dev":
                # Live site may lag this PR branch; verify local path instead.
                path_part = urllib.parse.urlparse(url).path.lstrip("/") or "index.html"
                if not (ROOT / path_part).is_file():
                    errors.append(f"ourdays.dev URL {url!r} has no matching local file {path_part!r}")
                continue
            status, detail = probe_url(url)
            if status != 200:
                errors.append(f"External URL check failed ({status} {detail}): {url}")
            else:
                print(f"  200 {url}")

    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify the Our Days static website (gh-pages).")
    ap.add_argument("--online", action="store_true", help="Also verify external HTTPS links with HTTP HEAD.")
    ap.add_argument("--agent-setup", help="Path to docs/Agent-setup.md from main for alignment checks.")
    ap.add_argument(
        "--allow-pending-checksum",
        action="store_true",
        help="Allow the pre-release Mac DMG SHA-256 placeholder (for pre-release verification only).",
    )
    args = ap.parse_args()

    errors = check_site(
        online=args.online,
        agent_setup_path=args.agent_setup,
        allow_pending_checksum=args.allow_pending_checksum,
    )
    if errors:
        print(f"FAIL ({len(errors)} issue(s)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("OK: all website checks passed (HTML, links, images, accessibility, EN/UK parity, llms.txt, privacy).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
