"""Unit tests for zeta-to-risu using strictly synthetic mock fixtures."""

from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from zeta_to_risu.converter import (  # noqa: E402
    RISU_FOLDER_PREFIX,
    ConvertOptions,
    build_character_card_v3,
    build_risu_native_lorebook,
    build_standalone_lorebook_v3,
)
from zeta_to_risu.exporter import (  # noqa: E402
    ExportOptions,
    export_charx_bytes,
    export_json_bytes,
    export_lorebook_bytes,
    export_lorebook_v3_bytes,
    export_png_bytes,
    make_placeholder_png,
    read_png_text_chunks,
    sanitize_filename,
)
from zeta_to_risu.parser import (  # noqa: E402
    ZetaParseError,
    normalize_zeta_url,
    parse_rsc_chunks,
    parse_zeta_html,
)


def _make_rsc_html(plot_obj: dict, text_chunks: dict[str, str] | None = None) -> str:
    """Build a synthetic Next.js App Router HTML page with RSC flight chunks."""
    lines: list[str] = []
    for cid, text in (text_chunks or {}).items():
        byte_len = len(text.encode("utf-8"))
        lines.append(f"{cid}:T{byte_len:x},{text}")
    payload_json = json.dumps({"plot": plot_obj}, ensure_ascii=False)
    lines.append(f"1a:{payload_json}\n")
    stream = "".join(lines)
    escaped = json.dumps(stream, ensure_ascii=False)[1:-1]
    return (
        "<!doctype html><html><head><title>Synthetic - 제타</title></head>"
        f'<body><script>self.__next_f.push([1,"{escaped}"])</script></body></html>'
    )


class TestUrlValidation(unittest.TestCase):
    def test_valid_urls(self) -> None:
        uid = "11111111-2222-3333-4444-555555555555"
        url, pid = normalize_zeta_url(f"https://zeta-ai.io/ko/plots/{uid}/profile?share_id=abc")
        self.assertEqual(url, f"https://zeta-ai.io/ko/plots/{uid}/profile")
        self.assertEqual(pid, uid)

        url2, _ = normalize_zeta_url(f"https://www.zeta-ai.io/ja/plots/{uid}")
        self.assertEqual(url2, f"https://zeta-ai.io/ja/plots/{uid}/profile")

        url3, _ = normalize_zeta_url(f"https://zeta-ai.io/plots/{uid}")
        self.assertEqual(url3, f"https://zeta-ai.io/ko/plots/{uid}/profile")

    def test_reject_auth_and_foreign_hosts(self) -> None:
        with self.assertRaises(ZetaParseError):
            normalize_zeta_url("https://zeta-ai.io/auth/login")
        with self.assertRaises(ZetaParseError):
            normalize_zeta_url("https://example.com/ko/plots/11111111-2222-3333-4444-555555555555/profile")
        with self.assertRaises(ZetaParseError):
            normalize_zeta_url("javascript:alert(1)")
        with self.assertRaises(ZetaParseError):
            normalize_zeta_url("https://zeta-ai.io/ko/plots/not-a-uuid/profile")


class TestRscAndParser(unittest.TestCase):
    def test_rsc_multibyte_text_chunk_decoding(self) -> None:
        korean_text = "별빛 도서관의 사서 아리아 🌟\n고대 서적을 수호한다."
        byte_len = len(korean_text.encode("utf-8"))
        stream = f'91:T{byte_len:x},{korean_text}92:{{"ok":true}}\n'
        chunks = parse_rsc_chunks(stream)
        self.assertEqual(chunks["91"], korean_text)
        self.assertEqual(chunks["92"], '{"ok":true}')

    def test_about_public_layout_and_lorebooks(self) -> None:
        long_world = "하늘 위에 떠 있는 시계탑 도시 에테리아.\n마력과 태엽이 공존한다."
        plot_obj = {
            "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "name": "시계탑의 기록자",
            "shortDescription": "시간을 기록하는 사서와 Guest의 만남",
            "longDescription": None,
            "isLongDescriptionPublic": True,
            "isAboutPublic": True,
            "isExampleConversationPublic": False,
            "isPrivate": False,
            "about": {
                "contents": [{"type": "text", "content": "$91"}],
                "characters": [
                    {
                        "characterId": "c1",
                        "name": "아리아",
                        "description": "차분하고 호기심 많은 시계탑 사서.",
                    }
                ],
            },
            "characters": [
                {
                    "id": "c1",
                    "name": "아리아",
                    "description": None,
                    "imageUrl": "https://image.zeta-ai.io/profile-image/example/c1.png",
                    "isProfileImageDeletedByAbusing": False,
                }
            ],
            "chatProfiles": [
                {
                    "name": "{{user}}",
                    "summary": "도시를 방문한 여행자",
                    "description": "오래된 회중시계를 지니고 있다.",
                }
            ],
            "intros": [
                {
                    "id": "i1",
                    "conversation": {
                        "messages": [
                            {
                                "type": "text",
                                "senderType": "BOT",
                                "senderId": "c1",
                                "speakerName": None,
                                "content": "어서 오세요, Guest님. 시계탑 도서관입니다.",
                            }
                        ]
                    },
                },
                {
                    "id": "i2",
                    "conversation": {
                        "messages": [
                            {
                                "type": "text",
                                "senderType": "BOT",
                                "senderId": "_NARRATOR_",
                                "speakerName": None,
                                "content": "*종소리가 울려 퍼진다.*",
                            },
                            {
                                "type": "text",
                                "senderType": "USER",
                                "senderId": None,
                                "speakerName": None,
                                "content": "여기가 어디죠?",
                            },
                        ]
                    },
                },
            ],
            "lorebooks": [
                {
                    "id": "lb-shared",
                    "title": "에테리아 세계관",
                    "description": "기본 지명 및 마법 규칙",
                    "isSharingEnabled": True,
                    "blacklisted": False,
                    "creator": {"username": "tester"},
                    "items": [
                        {
                            "id": "it-2",
                            "name": "태엽 마법",
                            "keywords": ["태엽", "마법"],
                            "content": "태엽 마법은 시간의 흐름을 미세하게 늦춘다.",
                            "sequence": 1,
                            "blacklisted": False,
                        },
                        {
                            "id": "it-1",
                            "name": "핵심 규칙",
                            "keywords": [],
                            "content": "항상 차분한 판타지 문체를 유지한다.",
                            "sequence": 0,
                            "blacklisted": False,
                        },
                        {
                            "id": "it-bl",
                            "name": "차단 항목",
                            "keywords": ["금지"],
                            "content": "제외되어야 함",
                            "sequence": 2,
                            "blacklisted": True,
                        },
                    ],
                },
                {
                    "id": "lb-local",
                    "title": "플롯 전용 메모",
                    "description": "비공유 로어북",
                    "isSharingEnabled": False,
                    "blacklisted": False,
                    "creator": {"username": "tester"},
                    "items": [
                        {
                            "id": "it-3",
                            "name": "비밀 서고",
                            "keywords": ["서고"],
                            "content": "지하 3층에 위치한다.",
                            "sequence": 0,
                            "blacklisted": False,
                        }
                    ],
                },
            ],
            "creator": {"nickname": "테스터", "username": "tester"},
            "creatorComment": "재미있게 즐겨주세요.",
            "hashtags": ["판타지", "도서관", "판타지"],
            "language": "KOREAN",
            "createdAt": "2026-09-01T00:00:00Z",
            "updatedAt": "2026-09-02T00:00:00Z",
        }
        html_doc = _make_rsc_html(plot_obj, {"91": long_world})
        plot = parse_zeta_html(
            html_doc,
            source_url="https://zeta-ai.io/ko/plots/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/profile",
        )

        self.assertEqual(plot.name, "시계탑의 기록자")
        self.assertEqual(plot.about_texts, [long_world])
        self.assertEqual(len(plot.characters), 1)
        self.assertEqual(plot.characters[0].description, "차분하고 호기심 많은 시계탑 사서.")
        self.assertEqual(plot.hashtags, ["판타지", "도서관"])

        card = build_character_card_v3(
            plot,
            ConvertOptions(
                include_lorebooks=True,
                shared_lorebooks_only=True,
                replace_guest_placeholder=True,
            ),
        )
        self.assertEqual(card["spec"], "chara_card_v3")
        self.assertEqual(card["spec_version"], "3.0")
        data = card["data"]
        self.assertIn(long_world, data["description"])
        self.assertIn("{{user}}", data["first_mes"])
        self.assertEqual(len(data["alternate_greetings"]), 1)
        self.assertIn("**{{user}}**:", data["alternate_greetings"][0])

        book = data["character_book"]
        # shared_lorebooks_only=True excludes lb-local, and blacklisted item is skipped
        self.assertEqual(len(book["entries"]), 2)
        self.assertTrue(book["entries"][0]["constant"])  # empty keywords -> constant
        self.assertEqual(book["entries"][0]["name"], "핵심 규칙")
        self.assertFalse(book["entries"][1]["constant"])
        self.assertEqual(book["entries"][1]["keys"], ["태엽", "마법"])

    def test_classic_long_description_layout(self) -> None:
        plot_obj = {
            "id": "12345678-1234-1234-1234-1234567890ab",
            "name": "클래식 플롯",
            "shortDescription": "한 줄 요약",
            "longDescription": "오래된 클래식 방식의 공개 상세 설명입니다.",
            "isLongDescriptionPublic": True,
            "isAboutPublic": False,
            "isExampleConversationPublic": False,
            "isPrivate": False,
            "about": None,
            "characters": [{"id": "c1", "name": "민수", "description": "친절한 대학생"}],
            "intros": [],
            "lorebooks": [],
            "creator": {"nickname": "작성자", "username": "author1"},
            "hashtags": ["일상"],
        }
        plot = parse_zeta_html(_make_rsc_html(plot_obj))
        self.assertEqual(plot.long_description, "오래된 클래식 방식의 공개 상세 설명입니다.")
        self.assertEqual(plot.characters[0].description, "친절한 대학생")

        lb_v3 = build_standalone_lorebook_v3(plot)
        self.assertEqual(lb_v3["spec"], "lorebook_v3")
        self.assertEqual(lb_v3["data"]["entries"], [])

    def test_private_plot_rejected(self) -> None:
        plot_obj = {
            "id": "12345678-1234-1234-1234-1234567890ab",
            "name": "비공개",
            "isLongDescriptionPublic": False,
            "isPrivate": True,
        }
        with self.assertRaises(ZetaParseError):
            parse_zeta_html(_make_rsc_html(plot_obj))


class TestExporters(unittest.TestCase):
    def test_charx_png_json_lorebook_exports(self) -> None:
        plot_obj = {
            "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "name": "테스트/캐릭터:이름*",
            "shortDescription": "테스트 요약",
            "longDescription": "테스트 상세 설명",
            "isLongDescriptionPublic": True,
            "isAboutPublic": False,
            "isPrivate": False,
            "characters": [{"id": "c1", "name": "테스트", "description": "설명"}],
            "intros": [
                {
                    "id": "i1",
                    "conversation": {
                        "messages": [
                            {
                                "type": "text",
                                "senderType": "BOT",
                                "senderId": "c1",
                                "content": "안녕하세요!",
                            }
                        ]
                    },
                }
            ],
            "lorebooks": [
                {
                    "id": "lb1",
                    "title": "세계관",
                    "isSharingEnabled": True,
                    "blacklisted": False,
                    "items": [
                        {
                            "id": "e1",
                            "name": "도시",
                            "keywords": ["도시"],
                            "content": "거대한 항구 도시.",
                            "sequence": 0,
                            "blacklisted": False,
                        }
                    ],
                }
            ],
        }
        plot = parse_zeta_html(_make_rsc_html(plot_obj))
        opts = ExportOptions(convert=ConvertOptions(), include_image=False)

        self.assertEqual(sanitize_filename(plot.name), "테스트_캐릭터_이름_")

        # .charx ZIP check
        charx = export_charx_bytes(plot, opts)
        with zipfile.ZipFile(io.BytesIO(charx), "r") as zf:
            self.assertIn("card.json", zf.namelist())
            card = json.loads(zf.read("card.json").decode("utf-8"))
            self.assertEqual(card["spec"], "chara_card_v3")
            self.assertEqual(len(card["data"]["character_book"]["entries"]), 1)

        # .png tEXt chunk round-trip check
        png_bytes, used_real = export_png_bytes(plot, opts)
        self.assertFalse(used_real)
        chunks = read_png_text_chunks(png_bytes)
        self.assertIn("ccv3", chunks)
        self.assertIn("chara", chunks)
        decoded_v3 = json.loads(base64.b64decode(chunks["ccv3"]).decode("utf-8"))
        decoded_v2 = json.loads(base64.b64decode(chunks["chara"]).decode("utf-8"))
        self.assertEqual(decoded_v3["spec"], "chara_card_v3")
        self.assertEqual(decoded_v2["spec"], "chara_card_v2")
        self.assertEqual(decoded_v3["data"]["name"], "테스트/캐릭터:이름*")

        # .json & standalone lorebook checks (RisuAI/RisuNest native + legacy lorebook_v3)
        raw_json_bytes = export_json_bytes(plot, opts)
        self.assertFalse(raw_json_bytes.startswith(b"\xef\xbb\xbf"))  # no UTF-8 BOM
        raw_json = json.loads(raw_json_bytes.decode("utf-8"))
        self.assertEqual(raw_json["spec"], "chara_card_v3")

        raw_lb_bytes = export_lorebook_bytes(plot, opts)
        self.assertFalse(raw_lb_bytes.startswith(b"\xef\xbb\xbf"))
        raw_lb = json.loads(raw_lb_bytes.decode("utf-8"))
        self.assertEqual(raw_lb["type"], "risu")
        self.assertEqual(raw_lb["ver"], 1)
        self.assertIsInstance(raw_lb["data"], list)
        self.assertEqual(len(raw_lb["data"]), 1)
        self.assertEqual(raw_lb["data"][0]["key"], "도시")
        self.assertEqual(raw_lb["data"][0]["mode"], "normal")

        raw_lb_v3 = json.loads(export_lorebook_v3_bytes(plot, opts).decode("utf-8"))
        self.assertEqual(raw_lb_v3["spec"], "lorebook_v3")
        self.assertEqual(len(raw_lb_v3["data"]["entries"]), 1)

        # placeholder png sanity
        placeholder = make_placeholder_png(32, 32)
        self.assertTrue(placeholder.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_risunest_lorebook_folders_and_charx_x_risu_assets(self) -> None:
        from unittest.mock import patch

        plot_obj = {
            "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "name": "폴더 테스트",
            "shortDescription": "멀티 로어북",
            "longDescription": "상세 설명",
            "isLongDescriptionPublic": True,
            "isAboutPublic": False,
            "isPrivate": False,
            "imageUrl": "https://image.zeta-ai.io/profile-image/example/main.png",
            "characters": [
                {
                    "id": "c1",
                    "name": "캐릭터A",
                    "description": "설명A",
                    "imageUrl": "https://image.zeta-ai.io/profile-image/example/c1.png",
                },
                {
                    "id": "c2",
                    "name": "캐릭터a",  # case-collision test
                    "description": "설명B",
                    "imageUrl": "https://image.zeta-ai.io/profile-image/example/c2.png",
                },
            ],
            "lorebooks": [
                {
                    "id": "lb-1",
                    "title": "세계관 북",
                    "isSharingEnabled": True,
                    "blacklisted": False,
                    "items": [
                        {
                            "id": "i1",
                            "name": "수도",
                            "keywords": ["수도", "왕성"],
                            "content": "왕국의 수도.",
                            "sequence": 0,
                            "blacklisted": False,
                        }
                    ],
                },
                {
                    "id": "lb-2",
                    "title": "규칙 북",
                    "isSharingEnabled": True,
                    "blacklisted": False,
                    "items": [
                        {
                            "id": "i2",
                            "name": "문체",
                            "keywords": [],
                            "content": "서사적 문체 유지.",
                            "sequence": 0,
                            "blacklisted": False,
                        }
                    ],
                },
            ],
        }
        plot = parse_zeta_html(_make_rsc_html(plot_obj))

        # 1. Native RisuAI / RisuNest folder grouping in character_book
        card = build_character_card_v3(plot, ConvertOptions(group_lorebooks_in_folders=True))
        entries = card["data"]["character_book"]["entries"]
        self.assertEqual(len(entries), 4)  # 2 folder rows + 2 item rows
        self.assertEqual(entries[0]["mode"], "folder")
        self.assertEqual(entries[0]["keys"], [f"{RISU_FOLDER_PREFIX}lb-1"])
        self.assertEqual(entries[1]["folder"], f"{RISU_FOLDER_PREFIX}lb-1")
        self.assertEqual(entries[2]["mode"], "folder")
        self.assertEqual(entries[3]["folder"], f"{RISU_FOLDER_PREFIX}lb-2")
        self.assertTrue(entries[3]["constant"])

        # 2. Native Risu standalone lorebook format with folders
        native_lb = build_risu_native_lorebook(plot, ConvertOptions(group_lorebooks_in_folders=True))
        self.assertEqual(native_lb["type"], "risu")
        self.assertEqual(native_lb["ver"], 1)
        self.assertEqual(len(native_lb["data"]), 4)
        self.assertEqual(native_lb["data"][0]["mode"], "folder")
        self.assertEqual(native_lb["data"][0]["key"], f"{RISU_FOLDER_PREFIX}lb-1")
        self.assertEqual(native_lb["data"][1]["folder"], f"{RISU_FOLDER_PREFIX}lb-1")
        self.assertEqual(native_lb["data"][1]["key"], "수도, 왕성")
        self.assertTrue(native_lb["data"][3]["alwaysActive"])

        # 3. Flat mode disables folders
        flat_lb = build_risu_native_lorebook(plot, ConvertOptions(group_lorebooks_in_folders=False))
        self.assertEqual(len(flat_lb["data"]), 2)
        self.assertTrue(all(row["mode"] == "normal" for row in flat_lb["data"]))

        # 4. .charx extra assets use x-risu-asset and collision-safe ASCII paths
        fake_png = make_placeholder_png(16, 16)
        with patch("zeta_to_risu.exporter.download_public_image", return_value=(fake_png, "png")):
            charx = export_charx_bytes(
                plot,
                ExportOptions(
                    convert=ConvertOptions(),
                    include_image=True,
                    include_extra_images=True,
                ),
            )
        with zipfile.ZipFile(io.BytesIO(charx), "r") as zf:
            names = zf.namelist()
            self.assertIn("assets/icon/images/main.png", names)
            self.assertIn("assets/other/asset_1.png", names)
            self.assertIn("assets/other/asset_2.png", names)
            # Ensure no case-insensitive sanitized path collision (RisuNest charx.rs rule)
            lowered = [n.lower() for n in names]
            self.assertEqual(len(lowered), len(set(lowered)))

            cjson = json.loads(zf.read("card.json").decode("utf-8"))
            assets = cjson["data"]["assets"]
            self.assertEqual(assets[0]["type"], "icon")
            self.assertEqual(assets[0]["name"], "main")
            self.assertEqual(assets[1]["type"], "x-risu-asset")
            self.assertEqual(assets[1]["uri"], "embeded://assets/other/asset_1.png")
            self.assertEqual(assets[2]["type"], "x-risu-asset")
            self.assertEqual(assets[2]["uri"], "embeded://assets/other/asset_2.png")


class TestGuiHelpers(unittest.TestCase):
    def test_preview_and_default_lorebook_selection(self) -> None:
        from zeta_to_risu.gui import (
            build_preview_text,
            default_selected_lorebook_ids,
            resolve_resource_path,
        )

        self.assertTrue(resolve_resource_path("assets/icon.ico").exists())

        plot_obj = {
            "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "name": "GUI 테스트",
            "shortDescription": "Guest를 맞이하는 캐릭터",
            "longDescription": "공개 상세 설명 텍스트",
            "isLongDescriptionPublic": True,
            "isAboutPublic": False,
            "isPrivate": False,
            "characters": [{"id": "c1", "name": "루나", "description": "안내자"}],
            "intros": [
                {
                    "id": "i1",
                    "conversation": {
                        "messages": [
                            {
                                "type": "text",
                                "senderType": "BOT",
                                "senderId": "c1",
                                "content": "반가워요, Guest님!",
                            }
                        ]
                    },
                }
            ],
            "lorebooks": [
                {
                    "id": "lb-ok",
                    "title": "정상 로어북",
                    "isSharingEnabled": True,
                    "blacklisted": False,
                    "items": [
                        {
                            "id": "x1",
                            "name": "항목",
                            "keywords": ["키"],
                            "content": "내용",
                            "sequence": 0,
                            "blacklisted": False,
                        }
                    ],
                },
                {
                    "id": "lb-bl",
                    "title": "차단 로어북",
                    "isSharingEnabled": True,
                    "blacklisted": True,
                    "items": [
                        {
                            "id": "x2",
                            "name": "항목2",
                            "keywords": ["키2"],
                            "content": "내용2",
                            "sequence": 0,
                            "blacklisted": False,
                        }
                    ],
                },
            ],
        }
        plot = parse_zeta_html(_make_rsc_html(plot_obj))
        preview = build_preview_text(plot, replace_guest=True)
        self.assertIn("공개 상세 설명 텍스트", preview)
        self.assertIn("반가워요, {{user}}님!", preview)
        self.assertEqual(default_selected_lorebook_ids(plot), {"lb-ok"})


if __name__ == "__main__":
    unittest.main()
