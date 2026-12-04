"""Command-line interface for zeta-to-risu."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import LEGAL_NOTICE_KO, __version__
from .converter import ConvertOptions
from .exporter import ExportOptions, write_exports
from .parser import ZetaParseError, fetch_and_parse_zeta_url, parse_zeta_html
from .web import serve_web_ui


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zeta-to-risu",
        description=(
            "공개된 제타(zeta-ai.io) 캐릭터 URL의 공개 정보만 RisuAI · RisuNest 호환 포맷"
            "(.charx, .png, .json, 네이티브 로어북)으로 변환합니다."
        ),
        epilog=LEGAL_NOTICE_KO,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "url",
        nargs="?",
        help="변환할 제타 캐릭터 공개 URL (예: https://zeta-ai.io/ko/plots/<UUID>/profile)",
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=["charx", "png", "json", "lorebook", "lorebook-v3", "all"],
        default="charx",
        help="출력 포맷 (기본값: charx — RisuAI/RisuNest 권장, lorebook=Risu 네이티브)",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default="./output",
        help="결과 파일 저장 디렉터리 (기본값: ./output)",
    )
    parser.add_argument(
        "--no-lorebook",
        action="store_true",
        help="연결된 로어북을 제외하고 캐릭터 정보만 변환",
    )
    parser.add_argument(
        "--shared-lorebooks-only",
        action="store_true",
        help="제타에서 공유 허용(isSharingEnabled=true)된 로어북만 포함",
    )
    parser.add_argument(
        "--flat-lorebook",
        action="store_true",
        help="여러 로어북을 RisuAI/RisuNest 폴더로 묶지 않고 단일 목록으로 펼침",
    )
    parser.add_argument(
        "--no-chat-profiles",
        action="store_true",
        help="추천 유저 페르소나(chatProfiles) 정보를 설명에서 제외",
    )
    parser.add_argument(
        "--replace-guest",
        action="store_true",
        help="본문 및 로어북의 Guest 표기를 {{user}}로 치환",
    )
    parser.add_argument(
        "--no-image",
        action="store_true",
        help="공개 대표 이미지를 다운로드하지 않음",
    )
    parser.add_argument(
        "--include-extra-images",
        action="store_true",
        help=".charx 생성 시 등장인물 추가 공개 이미지도 에셋으로 포함",
    )
    parser.add_argument(
        "--html-file",
        help="네트워크 요청 없이 로컬에 저장된 공개 제타 HTML 파일을 직접 변환",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="데스크톱 GUI 창 실행 (Windows/macOS/Linux)",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="로컬 웹 UI 서버 실행 (http://127.0.0.1:8080)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="--serve 모드 포트 번호 (기본값: 8080)",
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"zeta-to-risu {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.gui:
        from .gui import launch_gui

        launch_gui(initial_url=args.url or "")
        return 0

    if args.serve:
        serve_web_ui(host="127.0.0.1", port=args.port)
        return 0

    if not args.url and not args.html_file:
        parser.print_help()
        return 1

    print(LEGAL_NOTICE_KO)
    print("-" * 68)

    try:
        if args.html_file:
            html_text = Path(args.html_file).read_text(encoding="utf-8")
            plot = parse_zeta_html(html_text, source_url=args.url or "")
        else:
            plot = fetch_and_parse_zeta_url(args.url)
    except (ZetaParseError, OSError) as exc:
        print(f"[오류] {exc}", file=sys.stderr)
        return 1

    options = ExportOptions(
        convert=ConvertOptions(
            include_lorebooks=not args.no_lorebook,
            shared_lorebooks_only=args.shared_lorebooks_only,
            include_chat_profiles=not args.no_chat_profiles,
            replace_guest_placeholder=args.replace_guest,
            group_lorebooks_in_folders=not args.flat_lorebook,
        ),
        include_image=not args.no_image,
        include_extra_images=args.include_extra_images,
    )

    try:
        paths = write_exports(plot, args.output_dir, args.format, options)
    except Exception as exc:
        print(f"[내보내기 오류] {exc}", file=sys.stderr)
        return 1

    lb_total_items = sum(
        len([it for it in lb.items if not it.blacklisted])
        for lb in plot.lorebooks
        if not lb.blacklisted and (not args.shared_lorebooks_only or lb.is_sharing_enabled)
    )
    print(f"캐릭터(플롯): {plot.name}")
    if plot.creator_name or plot.creator_username:
        print(f"원작자: {plot.creator_name} (@{plot.creator_username})")
    print(
        f"공개 항목: 등장인물 {len(plot.characters)}명, 인트로 {len(plot.intros)}개, "
        f"로어북 {len(plot.lorebooks)}개 ({0 if args.no_lorebook else lb_total_items}개 항목 반영)"
    )
    print("생성된 파일:")
    for p in paths:
        print(f"  - {p.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
