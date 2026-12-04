"""Convert parsed public Zeta plot data into RisuAI & RisuNest compatible cards and lorebooks."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .parser import ZetaIntro, ZetaIntroMessage, ZetaLorebook, ZetaPlot

GUEST_PLACEHOLDER_RE = re.compile(r"(?<![A-Za-z0-9_])Guest(?![A-Za-z0-9_])")
# RisuAI & RisuNest native lorebook folder key prefix (verified in lorebook.svelte.ts)
RISU_FOLDER_PREFIX = "\uf000folder:"


@dataclass
class ConvertOptions:
    include_lorebooks: bool = True
    shared_lorebooks_only: bool = False
    selected_lorebook_ids: set[str] | None = None
    include_blacklisted_items: bool = False
    include_chat_profiles: bool = True
    replace_guest_placeholder: bool = False
    group_lorebooks_in_folders: bool = True


def _apply_placeholder(text: str, replace_guest: bool) -> str:
    if not replace_guest or not text:
        return text
    return GUEST_PLACEHOLDER_RE.sub("{{user}}", text)


def _iso_to_unix(iso_str: str | None) -> int | None:
    if not iso_str:
        return None
    try:
        cleaned = iso_str.replace("Z", "+00:00")
        return int(datetime.fromisoformat(cleaned).timestamp())
    except ValueError:
        return None


def _build_speaker_lookup(plot: ZetaPlot) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for ch in plot.characters:
        if ch.id:
            lookup[ch.id] = ch.name
    return lookup


def _format_intro(
    intro: ZetaIntro,
    speaker_lookup: dict[str, str],
    replace_guest: bool,
) -> str:
    """Format a Zeta intro conversation into a clean RisuAI/RisuNest greeting string."""
    msgs = intro.messages
    if not msgs:
        return ""

    has_user_turn = any(m.sender_type == "USER" for m in msgs)
    bot_speakers = {
        m.speaker_name or speaker_lookup.get(m.sender_id or "", "")
        for m in msgs
        if m.sender_type != "USER" and m.sender_id != "_NARRATOR_"
    }
    bot_speakers.discard("")
    multi_speaker = has_user_turn or len(bot_speakers) > 1

    blocks: list[str] = []
    for msg in msgs:
        content = _apply_placeholder(msg.content, replace_guest)
        if not multi_speaker:
            blocks.append(content)
            continue

        if msg.sender_type == "USER":
            blocks.append(f"**{{{{user}}}}**:\n{content}")
        elif msg.sender_id == "_NARRATOR_":
            blocks.append(content)
        else:
            speaker = msg.speaker_name or speaker_lookup.get(msg.sender_id or "", "")
            if speaker:
                blocks.append(f"**{speaker}**:\n{content}")
            else:
                blocks.append(content)

    return "\n\n".join(blocks).strip()


def _format_example_conversations(
    conversations: list[list[ZetaIntroMessage]],
    speaker_lookup: dict[str, str],
    replace_guest: bool,
) -> str:
    if not conversations:
        return ""
    blocks: list[str] = []
    for conv in conversations:
        lines = ["<START>"]
        for msg in conv:
            content = _apply_placeholder(msg.content, replace_guest)
            if msg.sender_type == "USER":
                lines.append(f"{{{{user}}}}: {content}")
            elif msg.sender_id == "_NARRATOR_":
                lines.append(content)
            else:
                speaker = msg.speaker_name or speaker_lookup.get(msg.sender_id or "", "{{char}}")
                lines.append(f"{speaker}: {content}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _select_lorebooks(plot: ZetaPlot, options: ConvertOptions) -> list[ZetaLorebook]:
    if not options.include_lorebooks:
        return []
    selected: list[ZetaLorebook] = []
    for lb in plot.lorebooks:
        if lb.blacklisted and not options.include_blacklisted_items:
            continue
        if options.shared_lorebooks_only and not lb.is_sharing_enabled:
            continue
        if options.selected_lorebook_ids is not None and lb.id not in options.selected_lorebook_ids:
            continue
        selected.append(lb)
    return selected


def _filtered_items(lb: ZetaLorebook, options: ConvertOptions):
    return [it for it in lb.items if not it.blacklisted or options.include_blacklisted_items]


def build_character_book(
    plot: ZetaPlot,
    options: ConvertOptions | None = None,
) -> dict[str, Any] | None:
    """Build a CCv3-compliant `character_book` compatible with both RisuAI and RisuNest.

    When multiple lorebooks are selected and `group_lorebooks_in_folders=True`,
    emits native RisuAI/RisuNest folder rows (`mode: "folder"`, `keys: ["\\uf000folder:<id>"]`)
    so entries stay cleanly organized by source lorebook.
    """
    opts = options or ConvertOptions()
    lorebooks = [lb for lb in _select_lorebooks(plot, opts) if _filtered_items(lb, opts)]
    use_folders = opts.group_lorebooks_in_folders and len(lorebooks) > 1
    entries: list[dict[str, Any]] = []
    order = 0

    for lb_idx, lb in enumerate(lorebooks):
        items = _filtered_items(lb, opts)
        folder_key: str | None = None

        if use_folders:
            folder_id = lb.id or f"zeta-lb-{lb_idx + 1}"
            folder_key = f"{RISU_FOLDER_PREFIX}{folder_id}"
            entries.append(
                {
                    "id": order,
                    "keys": [folder_key],
                    "secondary_keys": [],
                    "comment": lb.title,
                    "name": lb.title,
                    "content": "",
                    "constant": False,
                    "selective": False,
                    "insertion_order": order,
                    "enabled": True,
                    "position": "before_char",
                    "use_regex": False,
                    "case_sensitive": False,
                    "priority": 10,
                    "mode": "folder",
                    "extensions": {
                        "risu_case_sensitive": False,
                        "zeta_lorebook_id": lb.id,
                    },
                }
            )
            order += 1

        for item in items:
            keys = [_apply_placeholder(k, opts.replace_guest_placeholder) for k in item.keywords]
            content = _apply_placeholder(item.content, opts.replace_guest_placeholder)
            entry_name = item.name if (use_folders or len(lorebooks) == 1) else f"[{lb.title}] {item.name}"
            entry: dict[str, Any] = {
                "id": order,
                "keys": keys,
                "secondary_keys": [],
                "comment": entry_name,
                "name": entry_name,
                "content": content,
                "constant": len(keys) == 0,
                "selective": False,
                "insertion_order": order,
                "enabled": True,
                "position": "before_char",
                "use_regex": False,
                "case_sensitive": False,
                "priority": 10,
                "mode": "normal",
                "extensions": {
                    "risu_case_sensitive": False,
                    "zeta_lorebook_id": lb.id,
                    "zeta_lorebook_title": lb.title,
                    "zeta_item_id": item.id,
                },
            }
            if folder_key is not None:
                entry["folder"] = folder_key
            entries.append(entry)
            order += 1

    if not entries:
        return None

    lb_titles = ", ".join(lb.title for lb in lorebooks)
    return {
        "name": f"{plot.name} - Lorebook",
        "description": f"Converted from public Zeta lorebooks: {lb_titles}",
        "scan_depth": 4,
        "token_budget": 1024,
        "recursive_scanning": False,
        "extensions": {
            "risu_fullWordMatching": False,
        },
        "entries": entries,
    }


def build_risu_native_lorebook(
    plot: ZetaPlot,
    options: ConvertOptions | None = None,
) -> dict[str, Any]:
    """Build native RisuAI & RisuNest standalone lorebook JSON (`{"type": "risu", "ver": 1, "data": [...]}`).

    Verified against RisuNest `intake_classifier.rs` (`IntakeKind::Lorebook`)
    and `lorebook.svelte.ts` (`lorebookFileEntries` & `exportLoreBook`).
    """
    opts = options or ConvertOptions()
    lorebooks = [lb for lb in _select_lorebooks(plot, opts) if _filtered_items(lb, opts)]
    use_folders = opts.group_lorebooks_in_folders and len(lorebooks) > 1
    data: list[dict[str, Any]] = []
    order = 0

    for lb_idx, lb in enumerate(lorebooks):
        items = _filtered_items(lb, opts)
        folder_key: str | None = None

        if use_folders:
            folder_id = lb.id or f"zeta-lb-{lb_idx + 1}"
            folder_key = f"{RISU_FOLDER_PREFIX}{folder_id}"
            data.append(
                {
                    "key": folder_key,
                    "secondkey": "",
                    "insertorder": order,
                    "comment": lb.title,
                    "content": "",
                    "mode": "folder",
                    "alwaysActive": False,
                    "selective": False,
                    "useRegex": False,
                    "extentions": {"risu_case_sensitive": False},
                }
            )
            order += 1

        for item in items:
            keys = [_apply_placeholder(k, opts.replace_guest_placeholder) for k in item.keywords]
            content = _apply_placeholder(item.content, opts.replace_guest_placeholder)
            comment = item.name if (use_folders or len(lorebooks) == 1) else f"[{lb.title}] {item.name}"
            row: dict[str, Any] = {
                "key": ", ".join(keys),
                "secondkey": "",
                "insertorder": order,
                "comment": comment,
                "content": content,
                "mode": "normal",
                "alwaysActive": len(keys) == 0,
                "selective": False,
                "useRegex": False,
                "extentions": {
                    "risu_case_sensitive": False,
                    "zeta_lorebook_id": lb.id,
                    "zeta_lorebook_title": lb.title,
                    "zeta_item_id": item.id,
                },
            }
            if folder_key is not None:
                row["folder"] = folder_key
            data.append(row)
            order += 1

    return {
        "type": "risu",
        "ver": 1,
        "data": data,
    }


def build_standalone_lorebook_v3(
    plot: ZetaPlot,
    options: ConvertOptions | None = None,
) -> dict[str, Any]:
    """Build a CCv3 `lorebook_v3` JSON document (for third-party CCv3-spec tools)."""
    book = build_character_book(plot, options) or {
        "name": f"{plot.name} - Lorebook",
        "description": "No lorebook entries selected or available.",
        "scan_depth": 4,
        "token_budget": 1024,
        "recursive_scanning": False,
        "extensions": {},
        "entries": [],
    }
    return {
        "spec": "lorebook_v3",
        "data": book,
    }


def _build_description(plot: ZetaPlot, options: ConvertOptions) -> str:
    sections: list[str] = []
    rg = options.replace_guest_placeholder

    if plot.short_description:
        sections.append(f"# 개요\n{_apply_placeholder(plot.short_description, rg)}")

    if plot.about_texts:
        combined_about = "\n\n".join(_apply_placeholder(t, rg) for t in plot.about_texts)
        sections.append(f"# 세계관 및 배경\n{combined_about}")
    elif plot.long_description:
        sections.append(f"# 세계관 및 배경\n{_apply_placeholder(plot.long_description, rg)}")

    char_blocks: list[str] = []
    for ch in plot.characters:
        if ch.description:
            char_blocks.append(f"## {ch.name}\n{_apply_placeholder(ch.description, rg)}")
        else:
            char_blocks.append(f"## {ch.name}")
    if char_blocks:
        sections.append("# 등장인물\n" + "\n\n".join(char_blocks))

    if options.include_chat_profiles and plot.chat_profiles:
        persona_blocks: list[str] = []
        for idx, cp in enumerate(plot.chat_profiles, start=1):
            parts: list[str] = []
            if cp.summary:
                parts.append(_apply_placeholder(cp.summary, rg))
            if cp.description:
                parts.append(_apply_placeholder(cp.description, rg))
            if parts:
                label = f"{cp.name} (옵션 {idx})" if len(plot.chat_profiles) > 1 else cp.name
                persona_blocks.append(f"### {label}\n" + "\n".join(parts))
        if persona_blocks:
            sections.append("# 추천 유저 페르소나 ({{user}})\n" + "\n\n".join(persona_blocks))

    return "\n\n---\n\n".join(sections).strip()


def _build_creator_notes(plot: ZetaPlot) -> str:
    lines: list[str] = []
    if plot.creator_comment:
        lines.append(plot.creator_comment)
        lines.append("")

    creator_label = plot.creator_name
    if plot.creator_username:
        creator_label = (
            f"{plot.creator_name} (@{plot.creator_username})"
            if plot.creator_name
            else f"@{plot.creator_username}"
        )
    if creator_label:
        lines.append(f"Original Creator: {creator_label}")
    if plot.source_url:
        lines.append(f"Source URL: {plot.source_url}")

    flags = plot.public_flags
    if flags:
        vis = [
            f"소개글(about): {'공개' if flags.get('isAboutPublic') else '비공개/없음'}",
            f"상세설명(longDescription): {'공개' if flags.get('isLongDescriptionPublic') else '비공개/없음'}",
            f"예시대화: {'공개' if flags.get('isExampleConversationPublic') else '비공개'}",
        ]
        lines.append("Public Fields Imported: " + ", ".join(vis))

    lines.append(
        "\n[Notice] Converted from publicly visible Zeta page content only. "
        "Please respect the original creator's copyright and do not redistribute without permission."
    )
    return "\n".join(lines).strip()


def build_character_card_v3(
    plot: ZetaPlot,
    options: ConvertOptions | None = None,
    assets: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Build an official Character Card V3 (`chara_card_v3`) JSON object for RisuAI & RisuNest."""
    opts = options or ConvertOptions()
    speaker_lookup = _build_speaker_lookup(plot)

    greetings = [
        _format_intro(intro, speaker_lookup, opts.replace_guest_placeholder)
        for intro in plot.intros
    ]
    greetings = [g for g in greetings if g]
    first_mes = greetings[0] if greetings else ""
    alternate_greetings = greetings[1:] if len(greetings) > 1 else []

    mes_example = _format_example_conversations(
        plot.example_conversations,
        speaker_lookup,
        opts.replace_guest_placeholder,
    )

    creator_str = plot.creator_name
    if plot.creator_username and plot.creator_username != plot.creator_name:
        creator_str = (
            f"{plot.creator_name} (@{plot.creator_username})"
            if plot.creator_name
            else f"@{plot.creator_username}"
        )

    character_book = build_character_book(plot, opts)

    data: dict[str, Any] = {
        "name": plot.name,
        "description": _build_description(plot, opts),
        "personality": "",
        "scenario": _apply_placeholder(plot.short_description, opts.replace_guest_placeholder),
        "first_mes": first_mes,
        "mes_example": mes_example,
        "creator_notes": _build_creator_notes(plot),
        "system_prompt": "",
        "post_history_instructions": "",
        "alternate_greetings": alternate_greetings,
        "tags": list(plot.hashtags),
        "creator": creator_str,
        "character_version": "1.0",
        "extensions": {
            "zeta_to_risu": {
                "plot_id": plot.plot_id,
                "source_url": plot.source_url,
                "language": plot.language,
                "public_flags": plot.public_flags,
            }
        },
        # CCv3 fields
        "nickname": plot.characters[0].name if len(plot.characters) == 1 else "",
        "group_only_greetings": [],
        "source": [plot.source_url] if plot.source_url else [],
        "assets": assets
        if assets is not None
        else [
            {
                "type": "icon",
                "uri": "ccdefault:",
                "name": "main",
                "ext": "png",
            }
        ],
    }

    if character_book is not None:
        data["character_book"] = character_book

    created_ts = _iso_to_unix(plot.created_at)
    updated_ts = _iso_to_unix(plot.updated_at)
    if created_ts is not None:
        data["creation_date"] = created_ts
    if updated_ts is not None:
        data["modification_date"] = updated_ts

    return {
        "spec": "chara_card_v3",
        "spec_version": "3.0",
        "data": data,
    }


def build_character_card_v2_backfill(card_v3: dict[str, Any]) -> dict[str, Any]:
    """Create a CCv2 (`chara_card_v2`) backfill object from a CCv3 card for PNG `chara` chunk."""
    v3_data = card_v3["data"]
    v2_data: dict[str, Any] = {
        "name": v3_data.get("name", ""),
        "description": v3_data.get("description", ""),
        "personality": v3_data.get("personality", ""),
        "scenario": v3_data.get("scenario", ""),
        "first_mes": v3_data.get("first_mes", ""),
        "mes_example": v3_data.get("mes_example", ""),
        "creator_notes": v3_data.get("creator_notes", ""),
        "system_prompt": v3_data.get("system_prompt", ""),
        "post_history_instructions": v3_data.get("post_history_instructions", ""),
        "alternate_greetings": list(v3_data.get("alternate_greetings", [])),
        "tags": list(v3_data.get("tags", [])),
        "creator": v3_data.get("creator", ""),
        "character_version": v3_data.get("character_version", "1.0"),
        "extensions": copy.deepcopy(v3_data.get("extensions", {})),
    }
    if "character_book" in v3_data:
        v2_data["character_book"] = copy.deepcopy(v3_data["character_book"])

    return {
        "spec": "chara_card_v2",
        "spec_version": "2.0",
        "data": v2_data,
    }
