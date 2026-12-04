"""Parser for publicly visible Zeta (zeta-ai.io) character/plot pages.

Strictly reads only public HTML rendered for unauthenticated visitors on
allowed paths (`robots.txt`: Allow /, Disallow /auth/*). Performs no
authentication bypass, anti-bot circumvention, or private API access.
"""

from __future__ import annotations

import gzip
import html as html_lib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from typing import Any

from . import __version__

ALLOWED_HOSTS = {"zeta-ai.io", "www.zeta-ai.io"}
PLOT_PATH_RE = re.compile(
    r"^/(?:(?P<lang>[a-z]{2}(?:-[A-Z]{2})?)/)?plots/(?P<plot_id>[0-9a-fA-F-]{36})(?:/profile)?/?$"
)
RSC_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', re.DOTALL)
LD_JSON_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)
META_TAG_RE = re.compile(r"<meta\s+([^>]+)>", re.IGNORECASE)
META_ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)\s*=\s*["\']([^"\']*)["\']')
RSC_REF_RE = re.compile(r"^\$([0-9a-fA-F]+)$")

DEFAULT_USER_AGENT = (
    f"zeta-to-risu/{__version__} (+https://github.com/2u1jun/zeta-to-risu; "
    "public-page single-URL converter)"
)


class ZetaParseError(ValueError):
    """Raised when a URL is invalid or public Zeta plot data cannot be parsed."""


@dataclass
class ZetaCharacter:
    id: str
    name: str
    description: str = ""
    image_url: str | None = None


@dataclass
class ZetaChatProfile:
    name: str
    summary: str = ""
    description: str = ""
    image_url: str | None = None


@dataclass
class ZetaIntroMessage:
    sender_type: str  # "BOT" | "USER"
    sender_id: str | None
    speaker_name: str | None
    content: str


@dataclass
class ZetaIntro:
    id: str
    name: str | None = None
    description: str | None = None
    cover_image_url: str | None = None
    messages: list[ZetaIntroMessage] = field(default_factory=list)


@dataclass
class ZetaLorebookItem:
    id: str
    name: str
    keywords: list[str]
    content: str
    sequence: int = 0
    blacklisted: bool = False


@dataclass
class ZetaLorebook:
    id: str
    title: str
    description: str = ""
    creator_username: str = ""
    is_sharing_enabled: bool = True
    blacklisted: bool = False
    items: list[ZetaLorebookItem] = field(default_factory=list)


@dataclass
class ZetaPlot:
    plot_id: str
    source_url: str
    name: str
    short_description: str = ""
    long_description: str = ""
    about_texts: list[str] = field(default_factory=list)
    characters: list[ZetaCharacter] = field(default_factory=list)
    chat_profiles: list[ZetaChatProfile] = field(default_factory=list)
    intros: list[ZetaIntro] = field(default_factory=list)
    example_conversations: list[list[ZetaIntroMessage]] = field(default_factory=list)
    lorebooks: list[ZetaLorebook] = field(default_factory=list)
    creator_name: str = ""
    creator_username: str = ""
    creator_comment: str = ""
    hashtags: list[str] = field(default_factory=list)
    cover_image_url: str | None = None
    initial_room_image_url: str | None = None
    language: str = ""
    created_at: str | None = None
    updated_at: str | None = None
    public_flags: dict[str, bool] = field(default_factory=dict)

    def to_summary_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable summary for CLI/Web UI previews."""
        return {
            "plot_id": self.plot_id,
            "source_url": self.source_url,
            "name": self.name,
            "short_description": self.short_description,
            "long_description": self.long_description,
            "about_texts": self.about_texts,
            "characters": [
                {
                    "id": c.id,
                    "name": c.name,
                    "description": c.description,
                    "image_url": c.image_url,
                }
                for c in self.characters
            ],
            "chat_profiles": [
                {
                    "name": p.name,
                    "summary": p.summary,
                    "description": p.description,
                }
                for p in self.chat_profiles
            ],
            "intro_count": len(self.intros),
            "creator_name": self.creator_name,
            "creator_username": self.creator_username,
            "creator_comment": self.creator_comment,
            "hashtags": self.hashtags,
            "cover_image_url": self.cover_image_url,
            "language": self.language,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "public_flags": self.public_flags,
            "lorebooks": [
                {
                    "id": lb.id,
                    "title": lb.title,
                    "description": lb.description,
                    "creator_username": lb.creator_username,
                    "is_sharing_enabled": lb.is_sharing_enabled,
                    "blacklisted": lb.blacklisted,
                    "item_count": len([it for it in lb.items if not it.blacklisted]),
                    "total_item_count": len(lb.items),
                }
                for lb in self.lorebooks
            ],
        }


def normalize_zeta_url(url: str) -> tuple[str, str]:
    """Validate and normalize a public Zeta plot URL.

    Returns ``(normalized_profile_url, plot_id)``.
    Raises ``ZetaParseError`` for non-Zeta hosts, ``/auth/`` routes, or invalid paths.
    """
    raw = (url or "").strip()
    if not raw:
        raise ZetaParseError("URL이 비어 있습니다.")

    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ZetaParseError("http:// 또는 https://로 시작하는 공개 URL만 지원합니다.")

    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ZetaParseError(
            f"지원하지 않는 도메인입니다: {host!r} (zeta-ai.io 공개 URL만 허용됩니다)"
        )

    if parsed.path.startswith("/auth"):
        raise ZetaParseError("인증 경로(/auth/*)는 robots.txt 정책에 따라 접근할 수 없습니다.")

    match = PLOT_PATH_RE.match(parsed.path)
    if not match:
        raise ZetaParseError(
            "올바른 제타 캐릭터(플롯) 공개 URL 형식이 아닙니다. "
            "예: https://zeta-ai.io/ko/plots/<UUID>/profile"
        )

    lang = match.group("lang") or "ko"
    plot_id = match.group("plot_id").lower()
    normalized = f"https://zeta-ai.io/{lang}/plots/{plot_id}/profile"
    return normalized, plot_id


def fetch_public_html(url: str, timeout: int = 20) -> tuple[str, str]:
    """Fetch publicly accessible HTML for a validated Zeta plot URL.

    Returns ``(html_text, normalized_url)``.
    """
    normalized_url, _ = normalize_zeta_url(url)
    req = urllib.request.Request(
        normalized_url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if status >= 400:
                raise ZetaParseError(f"공개 페이지를 불러오지 못했습니다 (HTTP {status}).")
            data = resp.read()
            encoding = (resp.headers.get("Content-Encoding") or "").lower()
            if "gzip" in encoding:
                data = gzip.decompress(data)
            elif "deflate" in encoding:
                data = zlib.decompress(data)
            charset = resp.headers.get_content_charset() or "utf-8"
            return data.decode(charset, errors="replace"), normalized_url
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ZetaParseError(
                "캐릭터 페이지를 찾을 수 없습니다 (HTTP 404). 비공개이거나 삭제된 플롯일 수 있습니다."
            ) from exc
        if exc.code in (401, 403):
            raise ZetaParseError(
                f"공개 접근이 허용되지 않은 페이지입니다 (HTTP {exc.code}). 본 도구는 접근 제한을 우회하지 않습니다."
            ) from exc
        raise ZetaParseError(f"HTTP 요청 실패 (HTTP {exc.code}): {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise ZetaParseError(f"네트워크 오류로 페이지를 불러오지 못했습니다: {exc.reason}") from exc


def extract_rsc_stream(html_text: str) -> str:
    """Extract and concatenate Next.js App Router RSC flight payload strings."""
    parts: list[str] = []
    for match in RSC_PUSH_RE.finditer(html_text):
        escaped = match.group(1)
        try:
            parts.append(json.loads(f'"{escaped}"'))
        except json.JSONDecodeError:
            continue
    return "".join(parts)


def parse_rsc_chunks(stream: str) -> dict[str, str]:
    """Parse Next.js RSC flight chunks (`id:payload` and `id:T<hex_bytes>,<utf8>`).

    Operates on raw UTF-8 bytes so ``T<hexlen>,`` byte lengths remain exact for
    multibyte characters (Korean, Japanese, emojis).
    """
    raw = stream.encode("utf-8")
    chunks: dict[str, str] = {}
    i = 0
    n = len(raw)

    while i < n:
        while i < n and raw[i] in (10, 13):  # \n, \r
            i += 1
        if i >= n:
            break

        colon = raw.find(b":", i)
        if colon == -1:
            break
        chunk_id = raw[i:colon].decode("utf-8", errors="replace").strip()
        i = colon + 1
        if i >= n:
            break

        if raw[i : i + 1] == b"T":
            comma = raw.find(b",", i + 1)
            if comma == -1:
                break
            length_hex = raw[i + 1 : comma].decode("ascii", errors="ignore").strip()
            try:
                byte_len = int(length_hex, 16)
            except ValueError:
                nl = raw.find(b"\n", i)
                i = n if nl == -1 else nl + 1
                continue
            start = comma + 1
            end = min(start + byte_len, n)
            chunks[chunk_id] = raw[start:end].decode("utf-8", errors="replace")
            i = end
        else:
            nl = raw.find(b"\n", i)
            end = n if nl == -1 else nl
            chunks[chunk_id] = raw[i:end].decode("utf-8", errors="replace")
            i = n if nl == -1 else nl + 1

    return chunks


def resolve_rsc_refs(value: Any, chunks: dict[str, str], _depth: int = 0) -> Any:
    """Recursively resolve RSC `$<hex>` chunk references inside parsed JSON."""
    if _depth > 16:
        return value

    if isinstance(value, str):
        if value.startswith("$$"):
            return value[1:]
        m = RSC_REF_RE.match(value)
        if m:
            ref_id = m.group(1)
            if ref_id in chunks:
                target = chunks[ref_id]
                if target.startswith(("{", "[", '"')):
                    try:
                        parsed = json.loads(target)
                        return resolve_rsc_refs(parsed, chunks, _depth + 1)
                    except json.JSONDecodeError:
                        return target
                return target
        return value

    if isinstance(value, list):
        return [resolve_rsc_refs(item, chunks, _depth + 1) for item in value]

    if isinstance(value, dict):
        return {k: resolve_rsc_refs(v, chunks, _depth + 1) for k, v in value.items()}

    return value


def _find_plot_json_in_rsc(stream: str, chunks: dict[str, str]) -> dict[str, Any] | None:
    """Locate the main public plot JSON object inside the RSC stream."""
    dec = json.JSONDecoder()
    markers = ['"isLongDescriptionPublic"', '"shortDescription"', '"lorebooks"']

    for marker in markers:
        search_pos = 0
        while True:
            idx = stream.find(marker, search_pos)
            if idx == -1:
                break
            search_pos = idx + len(marker)

            # Search backwards from idx for enclosing JSON object starts
            window_start = max(0, idx - 250_000)
            brace_positions = [
                window_start + m.start() for m in re.finditer(r"\{", stream[window_start : idx + 1])
            ]
            for start in reversed(brace_positions):
                try:
                    candidate, end = dec.raw_decode(stream, start)
                except json.JSONDecodeError:
                    continue
                if end >= idx and isinstance(candidate, dict):
                    if "id" in candidate and "name" in candidate and (
                        "isLongDescriptionPublic" in candidate
                        or "shortDescription" in candidate
                        or "intros" in candidate
                    ):
                        return resolve_rsc_refs(candidate, chunks)
    return None


def _extract_fallback_metadata(html_text: str) -> dict[str, Any]:
    """Extract Schema.org JSON-LD and OpenGraph meta tags as graceful fallback."""
    meta: dict[str, Any] = {}
    for m in LD_JSON_RE.finditer(html_text):
        try:
            obj = json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("@type") == "CreativeWork":
            meta["name"] = obj.get("name") or ""
            meta["description"] = obj.get("description") or ""
            meta["image"] = obj.get("image")
            meta["url"] = obj.get("url")
            author = obj.get("author")
            if isinstance(author, dict):
                meta["author_name"] = author.get("name") or ""
                meta["author_username"] = author.get("additionalName") or ""
            break

    og: dict[str, str] = {}
    for m in META_TAG_RE.finditer(html_text):
        attrs = dict(META_ATTR_RE.findall(m.group(1)))
        key = attrs.get("property") or attrs.get("name")
        val = attrs.get("content")
        if key and val is not None:
            og[key.lower()] = html_lib.unescape(val)

    if not meta.get("name") and og.get("og:title"):
        title = og["og:title"]
        for suffix in (" - 제타", " - zeta", " | zeta"):
            if title.endswith(suffix):
                title = title[: -len(suffix)]
        meta["name"] = title.strip()
    if not meta.get("description") and og.get("og:description"):
        meta["description"] = og["og:description"]
    if not meta.get("image") and og.get("og:image"):
        meta["image"] = og["og:image"]
    if not meta.get("url") and og.get("og:url"):
        meta["url"] = og["og:url"]

    return meta


def _parse_messages(raw_messages: Any) -> list[ZetaIntroMessage]:
    out: list[ZetaIntroMessage] = []
    if not isinstance(raw_messages, list):
        return out
    for msg in raw_messages:
        if not isinstance(msg, dict):
            continue
        content = msg.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        out.append(
            ZetaIntroMessage(
                sender_type=str(msg.get("senderType") or "BOT"),
                sender_id=msg.get("senderId"),
                speaker_name=msg.get("speakerName"),
                content=content.strip(),
            )
        )
    return out


def parse_zeta_html(html_text: str, source_url: str = "") -> ZetaPlot:
    """Parse a public Zeta plot HTML page into a structured ``ZetaPlot``."""
    stream = extract_rsc_stream(html_text)
    chunks = parse_rsc_chunks(stream) if stream else {}
    plot_data = _find_plot_json_in_rsc(stream, chunks) if stream else None
    fallback = _extract_fallback_metadata(html_text)

    if not plot_data:
        # Graceful fallback when only OG/JSON-LD is present (must still look like a real plot)
        if fallback.get("name") and fallback.get("url") and "/plots/" in str(fallback.get("url")):
            norm_url, plot_id = normalize_zeta_url(source_url or str(fallback["url"]))
            return ZetaPlot(
                plot_id=plot_id,
                source_url=norm_url,
                name=str(fallback["name"]).strip(),
                short_description=str(fallback.get("description") or "").strip(),
                creator_name=str(fallback.get("author_name") or "").strip(),
                creator_username=str(fallback.get("author_username") or "").strip(),
                cover_image_url=fallback.get("image"),
                public_flags={
                    "isLongDescriptionPublic": False,
                    "isAboutPublic": False,
                    "isExampleConversationPublic": False,
                },
            )
        raise ZetaParseError(
            "공개 캐릭터 정보를 찾지 못했습니다. 비공개 플롯이거나 삭제된 URL, "
            "또는 제타 페이지 구조가 변경되었을 수 있습니다."
        )

    if plot_data.get("isPrivate") is True:
        raise ZetaParseError("비공개 설정된 캐릭터는 변환하지 않습니다.")

    plot_id = str(plot_data.get("id") or "")
    effective_url = source_url or str(fallback.get("url") or "")
    if not effective_url and plot_id:
        effective_url = f"https://zeta-ai.io/ko/plots/{plot_id}/profile"

    is_long_public = bool(plot_data.get("isLongDescriptionPublic"))
    is_about_public = bool(plot_data.get("isAboutPublic"))
    is_example_public = bool(plot_data.get("isExampleConversationPublic"))

    # Merge character records from `characters` and `about.characters`
    char_map: dict[str, ZetaCharacter] = {}
    char_order: list[str] = []

    for raw_char in plot_data.get("characters") or []:
        if not isinstance(raw_char, dict):
            continue
        cid = str(raw_char.get("id") or "")
        cname = str(raw_char.get("name") or "").strip()
        if not cname:
            continue
        key = cid or cname
        desc = raw_char.get("description")
        img = raw_char.get("imageUrl") if not raw_char.get("isProfileImageDeletedByAbusing") else None
        char_map[key] = ZetaCharacter(
            id=cid,
            name=cname,
            description=desc.strip() if isinstance(desc, str) else "",
            image_url=img if isinstance(img, str) else None,
        )
        char_order.append(key)

    about_texts: list[str] = []
    about = plot_data.get("about")
    if is_about_public and isinstance(about, dict):
        for block in about.get("contents") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                text = block.get("content")
                if isinstance(text, str) and text.strip():
                    about_texts.append(text.strip())

        for about_char in about.get("characters") or []:
            if not isinstance(about_char, dict):
                continue
            cid = str(about_char.get("characterId") or "")
            cname = str(about_char.get("name") or "").strip()
            cdesc = about_char.get("description")
            cdesc_str = cdesc.strip() if isinstance(cdesc, str) else ""
            key = cid if cid in char_map else cname
            if key in char_map:
                if cdesc_str and not char_map[key].description:
                    char_map[key].description = cdesc_str
                if cname and not char_map[key].name:
                    char_map[key].name = cname
            elif cname:
                new_key = cid or cname
                char_map[new_key] = ZetaCharacter(
                    id=cid,
                    name=cname,
                    description=cdesc_str,
                )
                char_order.append(new_key)

    characters = [char_map[k] for k in char_order if k in char_map]

    # Chat profiles (publicly suggested player personas)
    chat_profiles: list[ZetaChatProfile] = []
    for raw_cp in plot_data.get("chatProfiles") or []:
        if not isinstance(raw_cp, dict):
            continue
        summary = raw_cp.get("summary")
        desc = raw_cp.get("description")
        if not (isinstance(summary, str) and summary.strip()) and not (
            isinstance(desc, str) and desc.strip()
        ):
            continue
        chat_profiles.append(
            ZetaChatProfile(
                name=str(raw_cp.get("name") or "{{user}}").strip(),
                summary=summary.strip() if isinstance(summary, str) else "",
                description=desc.strip() if isinstance(desc, str) else "",
                image_url=raw_cp.get("imageUrl") if isinstance(raw_cp.get("imageUrl"), str) else None,
            )
        )

    # Public intro dialogues (greetings)
    intros: list[ZetaIntro] = []
    for raw_intro in plot_data.get("intros") or []:
        if not isinstance(raw_intro, dict):
            continue
        conv = raw_intro.get("conversation")
        msgs = _parse_messages(conv.get("messages") if isinstance(conv, dict) else None)
        if not msgs:
            continue
        intros.append(
            ZetaIntro(
                id=str(raw_intro.get("id") or ""),
                name=raw_intro.get("name") if isinstance(raw_intro.get("name"), str) else None,
                description=(
                    raw_intro.get("description")
                    if isinstance(raw_intro.get("description"), str)
                    else None
                ),
                cover_image_url=(
                    raw_intro.get("coverImageUrl")
                    if isinstance(raw_intro.get("coverImageUrl"), str)
                    else None
                ),
                messages=msgs,
            )
        )

    # Example conversations (only if creator set them public)
    example_conversations: list[list[ZetaIntroMessage]] = []
    if is_example_public and isinstance(plot_data.get("conversations"), list):
        for raw_conv in plot_data["conversations"]:
            if isinstance(raw_conv, dict):
                msgs = _parse_messages(raw_conv.get("messages"))
                if msgs:
                    example_conversations.append(msgs)
            elif isinstance(raw_conv, list):
                msgs = _parse_messages(raw_conv)
                if msgs:
                    example_conversations.append(msgs)

    # Publicly attached lorebooks
    lorebooks: list[ZetaLorebook] = []
    for raw_lb in plot_data.get("lorebooks") or []:
        if not isinstance(raw_lb, dict):
            continue
        raw_items = raw_lb.get("items")
        if not isinstance(raw_items, list):
            continue
        items: list[ZetaLorebookItem] = []
        for idx_item, raw_item in enumerate(raw_items):
            if not isinstance(raw_item, dict):
                continue
            content = raw_item.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            raw_kw = raw_item.get("keywords")
            if isinstance(raw_kw, list):
                keywords = [str(k).strip() for k in raw_kw if str(k).strip()]
            elif isinstance(raw_kw, str) and raw_kw.strip():
                keywords = [k.strip() for k in raw_kw.split(",") if k.strip()]
            else:
                keywords = []
            seq = raw_item.get("sequence")
            items.append(
                ZetaLorebookItem(
                    id=str(raw_item.get("id") or f"{idx_item}"),
                    name=str(raw_item.get("name") or f"Entry {idx_item + 1}").strip(),
                    keywords=keywords,
                    content=content.strip(),
                    sequence=int(seq) if isinstance(seq, int) else idx_item,
                    blacklisted=bool(raw_item.get("blacklisted")),
                )
            )
        items.sort(key=lambda x: x.sequence)
        lb_creator = raw_lb.get("creator")
        lb_creator_username = (
            str(lb_creator.get("username") or "").strip() if isinstance(lb_creator, dict) else ""
        )
        lorebooks.append(
            ZetaLorebook(
                id=str(raw_lb.get("id") or ""),
                title=str(raw_lb.get("title") or "Untitled Lorebook").strip(),
                description=str(raw_lb.get("description") or "").strip(),
                creator_username=lb_creator_username,
                is_sharing_enabled=bool(raw_lb.get("isSharingEnabled", True)),
                blacklisted=bool(raw_lb.get("blacklisted")),
                items=items,
            )
        )

    creator = plot_data.get("creator") if isinstance(plot_data.get("creator"), dict) else {}
    cover_url = None
    if not plot_data.get("isProfileImageDeletedByAbusing"):
        raw_img = plot_data.get("imageUrl") or fallback.get("image")
        if isinstance(raw_img, str) and raw_img.startswith("https://"):
            cover_url = raw_img

    long_desc = plot_data.get("longDescription")
    long_desc_str = long_desc.strip() if is_long_public and isinstance(long_desc, str) else ""

    short_desc = plot_data.get("shortDescription")
    short_desc_str = short_desc.strip() if isinstance(short_desc, str) else ""

    creator_comment = plot_data.get("creatorComment")
    creator_comment_str = creator_comment.strip() if isinstance(creator_comment, str) else ""

    raw_tags = plot_data.get("hashtags") or []
    hashtags = list(dict.fromkeys(str(t).strip() for t in raw_tags if str(t).strip()))

    return ZetaPlot(
        plot_id=plot_id,
        source_url=effective_url,
        name=str(plot_data.get("name") or fallback.get("name") or "Untitled").strip(),
        short_description=short_desc_str,
        long_description=long_desc_str,
        about_texts=about_texts,
        characters=characters,
        chat_profiles=chat_profiles,
        intros=intros,
        example_conversations=example_conversations,
        lorebooks=lorebooks,
        creator_name=str(creator.get("nickname") or fallback.get("author_name") or "").strip(),
        creator_username=str(creator.get("username") or fallback.get("author_username") or "").strip(),
        creator_comment=creator_comment_str,
        hashtags=hashtags,
        cover_image_url=cover_url,
        initial_room_image_url=(
            plot_data.get("initialRoomImageUrl")
            if isinstance(plot_data.get("initialRoomImageUrl"), str)
            else None
        ),
        language=str(plot_data.get("language") or "").strip(),
        created_at=plot_data.get("createdAt") if isinstance(plot_data.get("createdAt"), str) else None,
        updated_at=plot_data.get("updatedAt") if isinstance(plot_data.get("updatedAt"), str) else None,
        public_flags={
            "isLongDescriptionPublic": is_long_public,
            "isAboutPublic": is_about_public,
            "isExampleConversationPublic": is_example_public,
        },
    )


def fetch_and_parse_zeta_url(url: str, timeout: int = 20) -> ZetaPlot:
    """Convenience helper: fetch a single public Zeta URL and parse it."""
    html_text, normalized_url = fetch_public_html(url, timeout=timeout)
    return parse_zeta_html(html_text, source_url=normalized_url)
