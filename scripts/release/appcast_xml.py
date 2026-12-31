#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Strict Sparkle 2.10.1 appcast XML parser/renderer and CSP-safe release notes validator."""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from html import escape as html_escape
from html.parser import HTMLParser
import re
import sys
import xml.parsers.expat
from xml.sax.saxutils import escape as xml_escape, quoteattr as xml_quoteattr

sys.dont_write_bytecode = True

from macos_sparkle import (  # noqa: E402
    MIN_MACOS_VERSION,
    validate_build_number,
    validate_feed_url,
)

SPARKLE_NS = "http://www.andymatuschak.org/xml-namespaces/sparkle"
EXPECTED_NOTES_CSP = "default-src 'none'; style-src 'unsafe-inline'"
SPARKLE_SIG_PREFIX = b"<!-- sparkle-signatures:\n"
SPARKLE_SIG_SUFFIX = b"-->"

MAX_APPCAST_BYTES = 256 * 1024
MAX_NOTES_HTML_BYTES = 128 * 1024
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_APPCAST_ITEMS = 200
MAX_SUMMARY_BYTES = 1024

SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
BUILD_RE = re.compile(r"^[1-9][0-9]{0,18}$")
CSS_DANGEROUS_RE = re.compile(
    r"url\s*\(|@import|expression\s*\(|-moz-binding|behavior\s*:|javascript\s*:|data\s*:|https?\s*:|\\",
    re.IGNORECASE,
)
BIDI_CODEPOINTS = frozenset({0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)})
ALLOWED_NOTES_TAGS = frozenset(
    {"html", "head", "meta", "title", "style", "body", "h1", "h2", "p", "ul", "ol", "li", "code", "a"}
)
VOID_NOTES_TAGS = frozenset({"meta"})


class AppcastError(ValueError):
    """Sanitized appcast generation/verification error (never embeds secrets or child stderr)."""


@dataclass(frozen=True)
class AppcastItem:
    title: str
    pub_date: str
    build: int
    version: str
    minimum_system_version: str
    release_notes_url: str
    release_notes_signature: str
    release_notes_length: int
    enclosure_url: str
    enclosure_length: int
    enclosure_signature: str


def parse_semver(ver: str) -> tuple[int, int, int]:
    m = SEMVER_RE.fullmatch(ver)
    if not m:
        raise AppcastError(f"Invalid semantic version: {ver!r}")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def decode_canonical_b64(text: str, expected_len: int, label: str) -> bytes:
    if not isinstance(text, str) or not text or not text.isascii() or any(c.isspace() for c in text):
        raise AppcastError(f"Invalid base64 {label}")
    try:
        raw = base64.b64decode(text.encode("ascii"), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppcastError(f"Malformed base64 {label}") from exc
    if len(raw) != expected_len or base64.b64encode(raw).decode("ascii") != text:
        raise AppcastError(f"Wrong length or non-canonical base64 {label}")
    return raw


def validate_plain_text(text: str, *, max_bytes: int, label: str, allow_newlines: bool = False) -> str:
    if not isinstance(text, str) or not text.strip():
        raise AppcastError(f"{label} must be non-empty")
    if len(text.encode("utf-8")) > max_bytes:
        raise AppcastError(f"{label} exceeds {max_bytes} bytes")
    for ch in text:
        code = ord(ch)
        if allow_newlines and ch in ("\n", "\t"):
            continue
        if code <= 0x1F or 0x7F <= code <= 0x9F or code in BIDI_CODEPOINTS or code == 0x2014:
            raise AppcastError(f"{label} contains forbidden control, bidi, or em-dash character")
    return text


class _NotesValidator(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.csp_count = 0
        self.in_style = False
        self._css: list[str] = []

    def handle_decl(self, decl: str) -> None:
        if decl.strip().lower() != "doctype html":
            raise AppcastError("Disallowed HTML declaration in release notes")

    def handle_comment(self, data: str) -> None:
        raise AppcastError("HTML comments are forbidden in release notes")

    def handle_pi(self, data: str) -> None:
        raise AppcastError("Processing instructions are forbidden in release notes")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tl = tag.lower()
        if tl not in ALLOWED_NOTES_TAGS:
            raise AppcastError(f"Disallowed HTML tag <{tl}> in release notes")
        seen: dict[str, str] = {}
        for rk, rv in attrs:
            k = rk.lower()
            if k in seen or k.startswith("on") or k in ("src", "srcdoc", "action", "style"):
                raise AppcastError(f"Disallowed HTML attribute {k} in release notes")
            seen[k] = "" if rv is None else rv
        if tl == "meta":
            if seen.get("http-equiv", "").lower() == "content-security-policy":
                if seen.get("content") != EXPECTED_NOTES_CSP:
                    raise AppcastError("Release notes CSP header mismatch")
                self.csp_count += 1
            elif seen.get("charset", "").lower() != "utf-8":
                raise AppcastError("Disallowed <meta> tag in release notes")
        elif tl == "a":
            try:
                validate_feed_url(seen.get("href", ""), allow_loopback=False)
            except ValueError as exc:
                raise AppcastError("Release notes hyperlink must be a valid https:// URL") from exc
        elif tl == "style":
            self.in_style = True
            self._css = []

    def handle_endtag(self, tag: str) -> None:
        tl = tag.lower()
        if tl not in ALLOWED_NOTES_TAGS or tl in VOID_NOTES_TAGS:
            raise AppcastError(f"Disallowed end tag </{tl}> in release notes")
        if tl == "style":
            css = "".join(self._css)
            self._css = []
            self.in_style = False
            if CSS_DANGEROUS_RE.search(css):
                raise AppcastError("Disallowed CSS construct in release notes")

    def handle_data(self, data: str) -> None:
        if self.in_style:
            self._css.append(data)


def validate_release_notes_html(data: bytes) -> None:
    if not data or len(data) > MAX_NOTES_HTML_BYTES or b"\x00" in data:
        raise AppcastError("Release notes HTML empty, oversized, or contains NUL")
    text = data.decode("utf-8", errors="strict")
    validate_plain_text(text, max_bytes=MAX_NOTES_HTML_BYTES, label="release notes", allow_newlines=True)
    v = _NotesValidator()
    v.feed(text)
    v.close()
    if v.in_style:
        raise AppcastError("Unclosed <style> tag in release notes HTML")
    if v.csp_count != 1:
        raise AppcastError("Release notes HTML must declare exact CSP <meta> once")


def render_release_notes_html(version: str, summary: str, highlights: list[str] | tuple[str, ...] = ()) -> bytes:
    parse_semver(version)
    clean_sum = validate_plain_text(summary, max_bytes=MAX_SUMMARY_BYTES, label="summary")
    clean_hi = [validate_plain_text(h, max_bytes=MAX_SUMMARY_BYTES, label="highlight") for h in highlights]
    tag_url = f"https://github.com/FernandoX7/blood-crate/releases/tag/v{version}"
    ul_block = ""
    if clean_hi:
        rows = "\n".join(f"    <li>{html_escape(item, quote=True)}</li>" for item in clean_hi)
        ul_block = f"\n  <ul>\n{rows}\n  </ul>"
    doc = (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        f'  <meta http-equiv="Content-Security-Policy" content="{EXPECTED_NOTES_CSP}">\n'
        f"  <title>Blood Crate {html_escape(version, quote=True)}</title>\n"
        "  <style>\n"
        "    :root { color-scheme: light dark; }\n"
        "    body { font-family: -apple-system, BlinkMacSystemFont, sans-serif; font-size: 13px; line-height: 1.5; margin: 16px; }\n"
        "    h1 { font-size: 16px; margin: 0 0 8px; }\n"
        "    p, ul { margin: 0 0 10px; }\n"
        "    ul { padding-left: 20px; }\n"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        f"  <h1>Blood Crate {html_escape(version, quote=True)}</h1>\n"
        f"  <p>{html_escape(clean_sum, quote=True)}</p>{ul_block}\n"
        f'  <p><a href="{html_escape(tag_url, quote=True)}" rel="noopener noreferrer">'
        "Release notes and SHA-256 checksums on GitHub</a></p>\n"
        "</body>\n"
        "</html>\n"
    ).encode("utf-8")
    validate_release_notes_html(doc)
    return doc


def extract_sparkle_feed_signature(raw: bytes) -> tuple[bytes, bytes, int]:
    if not raw or len(raw) > MAX_APPCAST_BYTES:
        raise AppcastError("appcast.xml is empty or exceeds 256 KiB")
    first = raw.find(SPARKLE_SIG_PREFIX)
    if first < 0 or raw.find(SPARKLE_SIG_PREFIX, first + 1) >= 0:
        raise AppcastError("appcast.xml must contain exactly one sparkle-signatures trailing comment")
    content = raw[:first]
    b_start = first + len(SPARKLE_SIG_PREFIX)
    b_end = raw.find(SPARKLE_SIG_SUFFIX, b_start)
    if b_end < 0 or raw[b_end + len(SPARKLE_SIG_SUFFIX) :] not in (b"", b"\n"):
        raise AppcastError("appcast.xml sparkle-signatures block malformed")
    block = raw[b_start:b_end].decode("ascii", errors="strict")
    fields: dict[str, str] = {}
    for line in block.rstrip("\n").split("\n"):
        if ": " not in line:
            raise AppcastError("Malformed sparkle-signatures line")
        k, v = line.split(": ", 1)
        if k not in ("edSignature", "length") or k in fields:
            raise AppcastError("Unexpected field in sparkle-signatures")
        fields[k] = v
    if set(fields) != {"edSignature", "length"}:
        raise AppcastError("Missing edSignature or length in sparkle-signatures")
    sig = decode_canonical_b64(fields["edSignature"], 64, "appcast edSignature")
    if not BUILD_RE.fullmatch(fields["length"]):
        raise AppcastError("Invalid sparkle-signatures length")
    declared = int(fields["length"])
    if declared != len(content):
        raise AppcastError("appcast.xml content length mismatch")
    return content, sig, declared


class _Node:
    __slots__ = ("tag", "attrs", "children", "text_parts")

    def __init__(self, tag: str, attrs: dict[str, str]) -> None:
        self.tag = tag
        self.attrs = attrs
        self.children: list[_Node] = []
        self.text_parts: list[str] = []

    @property
    def text(self) -> str:
        return "".join(self.text_parts)


def _parse_xml_strict(content: bytes) -> _Node:
    if b"\x00" in content:
        raise AppcastError("appcast.xml contains NUL bytes")
    parser = xml.parsers.expat.ParserCreate(encoding="UTF-8", namespace_separator=" ")
    parser.buffer_text = True
    roots: list[_Node] = []
    stack: list[_Node] = []

    def _forbid(*_args: object) -> int:
        raise AppcastError("appcast.xml forbids DOCTYPE, entities, and processing instructions")

    def _start(name: str, attrs: dict[str, str]) -> None:
        node = _Node(name, dict(attrs))
        (stack[-1].children if stack else roots).append(node)
        stack.append(node)

    parser.StartDoctypeDeclHandler = _forbid
    parser.EntityDeclHandler = _forbid
    parser.UnparsedEntityDeclHandler = _forbid
    parser.NotationDeclHandler = _forbid
    parser.ExternalEntityRefHandler = _forbid
    parser.ProcessingInstructionHandler = _forbid
    parser.StartElementHandler = _start
    parser.EndElementHandler = lambda _n: stack.pop()
    parser.CharacterDataHandler = lambda chunk: stack[-1].text_parts.append(chunk) if stack else None
    try:
        parser.Parse(content, True)
    except xml.parsers.expat.ExpatError as exc:
        raise AppcastError("Malformed appcast XML") from exc
    if len(roots) != 1 or stack:
        raise AppcastError("Incomplete appcast XML")
    return roots[0]


def _sp(local: str) -> str:
    return f"{SPARKLE_NS} {local}"


def parse_appcast_items(content: bytes, *, allow_loopback_urls: bool = False) -> list[AppcastItem]:
    rss = _parse_xml_strict(content)
    if rss.tag != "rss" or rss.attrs != {"version": "2.0"} or len(rss.children) != 1:
        raise AppcastError("Invalid <rss> root in appcast.xml")
    channel = rss.children[0]
    if channel.tag != "channel":
        raise AppcastError("Missing <channel> in appcast.xml")
    items: list[AppcastItem] = []
    req = {
        "title", "pubDate", _sp("version"), _sp("shortVersionString"),
        _sp("minimumSystemVersion"), _sp("releaseNotesLink"), "enclosure",
    }
    for child in channel.children:
        if child.tag != "item":
            continue
        by_tag: dict[str, _Node] = {}
        for c in child.children:
            if c.tag in by_tag:
                raise AppcastError("Duplicate element inside appcast <item>")
            by_tag[c.tag] = c
        if not req <= set(by_tag):
            raise AppcastError("Missing required element(s) in appcast <item>")
        version = by_tag[_sp("shortVersionString")].text
        parse_semver(version)
        build = validate_build_number(by_tag[_sp("version")].text)
        pub_date = by_tag["pubDate"].text
        try:
            parsed_dt = parsedate_to_datetime(pub_date)
        except (TypeError, ValueError) as exc:
            raise AppcastError("Invalid appcast pubDate") from exc
        if parsed_dt.tzinfo is None:
            raise AppcastError("appcast pubDate missing timezone")
        min_os = by_tag[_sp("minimumSystemVersion")].text
        if min_os != MIN_MACOS_VERSION:
            raise AppcastError(f"minimumSystemVersion must be {MIN_MACOS_VERSION}")
        rn = by_tag[_sp("releaseNotesLink")]
        rn_url = validate_feed_url(rn.text, allow_loopback=allow_loopback_urls)
        rn_sig = rn.attrs.get(_sp("edSignature"), "")
        decode_canonical_b64(rn_sig, 64, "releaseNotesLink edSignature")
        rn_len = validate_build_number(rn.attrs.get(_sp("length"), ""))
        enc = by_tag["enclosure"]
        enc_url = validate_feed_url(enc.attrs.get("url", ""), allow_loopback=allow_loopback_urls)
        enc_sig = enc.attrs.get(_sp("edSignature"), "")
        decode_canonical_b64(enc_sig, 64, "enclosure edSignature")
        enc_len = validate_build_number(enc.attrs.get("length", ""))
        items.append(
            AppcastItem(
                title=by_tag["title"].text,
                pub_date=pub_date,
                build=build,
                version=version,
                minimum_system_version=min_os,
                release_notes_url=rn_url,
                release_notes_signature=rn_sig,
                release_notes_length=rn_len,
                enclosure_url=enc_url,
                enclosure_length=enc_len,
                enclosure_signature=enc_sig,
            )
        )
    if not items or len(items) > MAX_APPCAST_ITEMS:
        raise AppcastError("appcast.xml must contain 1..200 items")
    for prev, curr in zip(items, items[1:]):
        if curr.build >= prev.build or parse_semver(curr.version) >= parse_semver(prev.version):
            raise AppcastError("appcast.xml items must have strictly descending version/build")
    return items


def render_appcast_xml(items: list[AppcastItem], *, channel_link: str = "https://bloodcrate.com") -> bytes:
    ordered = sorted(items, key=lambda it: it.build, reverse=True)
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<rss version="2.0" xmlns:sparkle={xml_quoteattr(SPARKLE_NS)}>',
        "  <channel>",
        "    <title>Blood Crate Updates</title>",
        f"    <link>{xml_escape(channel_link)}</link>",
        "    <description>Signed release feed for Blood Crate on Apple Silicon macOS.</description>",
        "    <language>en</language>",
    ]
    for it in ordered:
        lines.extend(
            [
                "    <item>",
                f"      <title>{xml_escape(it.title)}</title>",
                f"      <pubDate>{xml_escape(it.pub_date)}</pubDate>",
                f"      <sparkle:version>{it.build}</sparkle:version>",
                f"      <sparkle:shortVersionString>{xml_escape(it.version)}</sparkle:shortVersionString>",
                f"      <sparkle:minimumSystemVersion>{xml_escape(it.minimum_system_version)}</sparkle:minimumSystemVersion>",
                "      <sparkle:releaseNotesLink",
                f"        sparkle:edSignature={xml_quoteattr(it.release_notes_signature)}",
                f'        sparkle:length="{it.release_notes_length}">{xml_escape(it.release_notes_url)}</sparkle:releaseNotesLink>',
                "      <enclosure",
                f"        url={xml_quoteattr(it.enclosure_url)}",
                f'        length="{it.enclosure_length}"',
                '        type="application/octet-stream"',
                f"        sparkle:edSignature={xml_quoteattr(it.enclosure_signature)} />",
                "    </item>",
            ]
        )
    lines.extend(["  </channel>", "</rss>", ""])
    return "\n".join(lines).encode("utf-8")
