#!/usr/bin/env python3
"""
卒業論文 自動構成チェック・書式修正・PDF出力ツール

Google ドキュメントから生徒の卒業論文を読み取り、
設定ファイルに基づいて構成チェック・書式修正・PDF出力を行います。

使い方:
    python thesis_formatter.py                    # 全生徒を処理
    python thesis_formatter.py --check-only       # チェックのみ（修正しない）
    python thesis_formatter.py --student 12345    # 特定の生徒のみ
    python thesis_formatter.py --report           # レポートのみ出力
"""

import argparse
import csv
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
import io

# Google API のスコープ
SCOPES = [
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/drive",
]


# ============================================================
# データクラス
# ============================================================

@dataclass
class Student:
    """生徒情報"""
    student_id: str
    name: str
    doc_url: str
    doc_id: str = ""

    def __post_init__(self):
        # Google Docs URLからドキュメントIDを抽出
        match = re.search(r"/d/([a-zA-Z0-9_-]+)", self.doc_url)
        if match:
            self.doc_id = match.group(1)
        else:
            # URLそのものがIDの場合
            self.doc_id = self.doc_url


@dataclass
class CheckResult:
    """チェック結果"""
    student: Student
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    info: list = field(default_factory=list)
    sections_found: list = field(default_factory=list)
    total_chars: int = 0
    is_valid: bool = False


# ============================================================
# Google API 認証
# ============================================================

def get_google_services():
    """Google Docs / Drive APIのサービスを取得"""
    creds = None
    token_path = Path("token.json")
    credentials_path = Path("credentials.json")

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not credentials_path.exists():
                print("エラー: credentials.json が見つかりません。")
                print("Google Cloud Console からOAuth 2.0クライアントIDを")
                print("ダウンロードして credentials.json として保存してください。")
                sys.exit(1)
            flow = InstalledAppFlow.from_client_secrets_file(
                str(credentials_path), SCOPES
            )
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json())

    docs_service = build("docs", "v1", credentials=creds)
    drive_service = build("drive", "v3", credentials=creds)
    return docs_service, drive_service


# ============================================================
# 設定ファイル読み込み
# ============================================================

def load_config(config_path: str = "thesis_config.json") -> dict:
    """設定ファイルを読み込む"""
    path = Path(config_path)
    if not path.exists():
        print(f"エラー: 設定ファイル '{config_path}' が見つかりません。")
        sys.exit(1)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_students(csv_path: str) -> list[Student]:
    """生徒リストCSVを読み込む"""
    path = Path(csv_path)
    if not path.exists():
        print(f"エラー: 生徒リスト '{csv_path}' が見つかりません。")
        sys.exit(1)

    students = []
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            students.append(Student(
                student_id=row["学籍番号"].strip(),
                name=row["氏名"].strip(),
                doc_url=row["GoogleドキュメントURL"].strip(),
            ))
    return students


# ============================================================
# ドキュメント解析
# ============================================================

def extract_document_structure(docs_service, doc_id: str) -> dict:
    """Googleドキュメントの構造を解析する"""
    doc = docs_service.documents().get(documentId=doc_id).execute()
    content = doc.get("body", {}).get("content", [])

    structure = {
        "title": doc.get("title", ""),
        "headings": [],
        "paragraphs": [],
        "total_chars": 0,
        "raw_content": content,
        "named_styles": doc.get("namedStyles", {}),
    }

    for element in content:
        if "paragraph" not in element:
            continue
        paragraph = element["paragraph"]
        style = paragraph.get("paragraphStyle", {})
        named_style = style.get("namedStyleType", "NORMAL_TEXT")

        # テキスト内容を抽出
        text = ""
        for elem in paragraph.get("elements", []):
            text_run = elem.get("textRun", {})
            text += text_run.get("content", "")

        text = text.strip()
        if not text:
            continue

        structure["total_chars"] += len(text)

        # 見出しを検出
        if named_style.startswith("HEADING"):
            level = int(named_style.replace("HEADING_", ""))
            structure["headings"].append({
                "text": text,
                "level": level,
                "style": style,
                "start_index": element.get("startIndex", 0),
                "end_index": element.get("endIndex", 0),
            })
        else:
            structure["paragraphs"].append({
                "text": text,
                "style": style,
                "named_style": named_style,
                "start_index": element.get("startIndex", 0),
                "end_index": element.get("endIndex", 0),
                "elements": paragraph.get("elements", []),
            })

    return structure


# ============================================================
# 構成チェック
# ============================================================

def check_structure(structure: dict, config: dict, student: Student) -> CheckResult:
    """ドキュメントの構成をチェックする"""
    result = CheckResult(student=student)
    result.total_chars = structure["total_chars"]
    sections = config.get("sections", [])
    validation = config.get("validation_rules", {})
    headings = structure["headings"]

    # --- 見出しの検出 ---
    found_sections = []
    for heading in headings:
        found_sections.append(heading["text"])
    result.sections_found = found_sections

    # --- 必須セクションのチェック ---
    for section in sections:
        if not section.get("required", False):
            continue
        title = section["title"]
        # 「第1章」などは部分一致で検索
        matched = False
        for found in found_sections:
            if title in found or _fuzzy_match(title, found):
                matched = True
                break
        if not matched and section.get("heading_level", 1) > 0:
            result.errors.append(f"必須セクション「{title}」が見つかりません。")

    # --- 文字数チェック ---
    min_total = validation.get("min_total_chars", 0)
    max_total = validation.get("max_total_chars", float("inf"))
    if result.total_chars < min_total:
        result.errors.append(
            f"総文字数が不足しています（{result.total_chars}文字 / 最低{min_total}文字）。"
        )
    if result.total_chars > max_total:
        result.warnings.append(
            f"総文字数が上限を超えています（{result.total_chars}文字 / 上限{max_total}文字）。"
        )

    # --- セクション数チェック ---
    min_sections = validation.get("min_sections", 0)
    if len(found_sections) < min_sections:
        result.errors.append(
            f"セクション数が不足しています（{len(found_sections)}個 / 最低{min_sections}個）。"
        )

    # --- 参考文献チェック ---
    if validation.get("require_references", False):
        ref_found = any("参考文献" in s for s in found_sections)
        if not ref_found:
            result.errors.append("「参考文献」セクションが見つかりません。")

    # --- セクション内の最低文字数チェック ---
    for section in sections:
        min_chars = section.get("min_chars", 0)
        if min_chars <= 0:
            continue
        title = section["title"]
        section_text = _get_section_text(structure, title)
        if section_text is not None and len(section_text) < min_chars:
            result.warnings.append(
                f"「{title}」の文字数が少なめです"
                f"（{len(section_text)}文字 / 推奨{min_chars}文字以上）。"
            )

    result.info.append(f"総文字数: {result.total_chars}文字")
    result.info.append(f"検出セクション: {', '.join(found_sections)}")
    result.is_valid = len(result.errors) == 0
    return result


def _fuzzy_match(expected: str, actual: str) -> bool:
    """セクション名の柔軟なマッチング"""
    # 「はじめに」→「序論」、「おわりに」→「結論」等の同義語対応
    synonyms = {
        "はじめに": ["序論", "序章", "導入", "イントロダクション"],
        "おわりに": ["結論", "終章", "まとめ", "結び", "おわりに"],
        "参考文献": ["引用文献", "文献一覧", "参考資料", "References"],
        "謝辞": ["謝辞", "あとがき"],
    }
    if expected in synonyms:
        return any(syn in actual for syn in synonyms[expected])
    return False


def _get_section_text(structure: dict, section_title: str) -> Optional[str]:
    """特定のセクションのテキストを取得する"""
    headings = structure["headings"]
    paragraphs = structure["paragraphs"]

    # セクションの開始・終了インデックスを特定
    start_idx = None
    end_idx = None
    for i, h in enumerate(headings):
        if section_title in h["text"] or _fuzzy_match(section_title, h["text"]):
            start_idx = h["end_index"]
            if i + 1 < len(headings):
                end_idx = headings[i + 1]["start_index"]
            break

    if start_idx is None:
        return None

    # 該当範囲のパラグラフテキストを結合
    section_text = ""
    for p in paragraphs:
        p_start = p["start_index"]
        if p_start >= start_idx and (end_idx is None or p_start < end_idx):
            section_text += p["text"]

    return section_text


# ============================================================
# 書式修正
# ============================================================

def fix_formatting(docs_service, doc_id: str, structure: dict, config: dict):
    """ドキュメントの書式を設定ファイルに基づいて修正する"""
    fmt = config.get("format_rules", {})
    requests = []

    # --- 見出しの書式修正 ---
    for heading in structure["headings"]:
        start = heading["start_index"]
        end = heading["end_index"]
        level = heading["level"]

        if level == 1:
            font_size = fmt.get("heading1_font_size", 18)
        elif level == 2:
            font_size = fmt.get("heading2_font_size", 14)
        else:
            font_size = fmt.get("body_font_size", 10.5)

        heading_font = fmt.get("heading_font_family", "ＭＳ ゴシック")

        requests.append({
            "updateTextStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "textStyle": {
                    "fontSize": {"magnitude": font_size, "unit": "PT"},
                    "weightedFontFamily": {"fontFamily": heading_font},
                    "bold": True,
                },
                "fields": "fontSize,weightedFontFamily,bold",
            }
        })

    # --- 本文の書式修正 ---
    body_font_size = fmt.get("body_font_size", 10.5)
    body_font = fmt.get("font_family", "ＭＳ 明朝")
    line_spacing = fmt.get("line_spacing", 2.0)
    indent_first = fmt.get("indent_first_line", True)
    indent_size = fmt.get("indent_size_chars", 1)

    for para in structure["paragraphs"]:
        start = para["start_index"]
        end = para["end_index"]
        named_style = para.get("named_style", "NORMAL_TEXT")

        if named_style != "NORMAL_TEXT":
            continue

        # テキストスタイル
        requests.append({
            "updateTextStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "textStyle": {
                    "fontSize": {"magnitude": body_font_size, "unit": "PT"},
                    "weightedFontFamily": {"fontFamily": body_font},
                },
                "fields": "fontSize,weightedFontFamily",
            }
        })

        # 段落スタイル（行間・字下げ）
        para_style_update = {
            "lineSpacing": line_spacing * 100,  # パーセント表記
            "spaceAbove": {"magnitude": 0, "unit": "PT"},
            "spaceBelow": {"magnitude": 0, "unit": "PT"},
        }

        if indent_first:
            # 1文字分のインデント（約10.5pt × indent_size）
            indent_pt = body_font_size * indent_size
            para_style_update["indentFirstLine"] = {
                "magnitude": indent_pt, "unit": "PT"
            }

        requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": para_style_update,
                "fields": "lineSpacing,spaceAbove,spaceBelow,indentFirstLine",
            }
        })

    # --- ページ余白の設定 ---
    margin_top = fmt.get("page_margin_top_mm", 30)
    margin_bottom = fmt.get("page_margin_bottom_mm", 25)
    margin_left = fmt.get("page_margin_left_mm", 30)
    margin_right = fmt.get("page_margin_right_mm", 25)

    requests.append({
        "updateDocumentStyle": {
            "documentStyle": {
                "marginTop": {"magnitude": mm_to_pt(margin_top), "unit": "PT"},
                "marginBottom": {"magnitude": mm_to_pt(margin_bottom), "unit": "PT"},
                "marginLeft": {"magnitude": mm_to_pt(margin_left), "unit": "PT"},
                "marginRight": {"magnitude": mm_to_pt(margin_right), "unit": "PT"},
            },
            "fields": "marginTop,marginBottom,marginLeft,marginRight",
        }
    })

    # --- API呼び出し ---
    if requests:
        docs_service.documents().batchUpdate(
            documentId=doc_id,
            body={"requests": requests},
        ).execute()
        print(f"  書式修正完了（{len(requests)}件の変更）")


def mm_to_pt(mm: float) -> float:
    """ミリメートルをポイントに変換"""
    return mm * 72.0 / 25.4


# ============================================================
# PDF出力
# ============================================================

def export_pdf(drive_service, doc_id: str, output_path: str):
    """GoogleドキュメントをPDFとしてエクスポートする"""
    request = drive_service.files().export_media(
        fileId=doc_id, mimeType="application/pdf"
    )
    output_dir = Path(output_path).parent
    output_dir.mkdir(parents=True, exist_ok=True)

    fh = io.BytesIO()
    downloader = MediaIoBaseDownload(fh, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()

    with open(output_path, "wb") as f:
        f.write(fh.getvalue())


# ============================================================
# レポート生成
# ============================================================

def generate_report(results: list[CheckResult], config: dict, output_dir: str):
    """全生徒のチェック結果をレポートとして出力する"""
    report_dir = Path(output_dir)
    report_dir.mkdir(parents=True, exist_ok=True)

    # --- 個別レポート ---
    for r in results:
        report_path = report_dir / f"{r.student.student_id}_{r.student.name}_チェック結果.txt"
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(f"=== 卒業論文チェック結果 ===\n")
            f.write(f"学籍番号: {r.student.student_id}\n")
            f.write(f"氏名: {r.student.name}\n")
            f.write(f"判定: {'合格' if r.is_valid else '要修正'}\n\n")

            if r.errors:
                f.write("【エラー（必ず修正）】\n")
                for e in r.errors:
                    f.write(f"  ✗ {e}\n")
                f.write("\n")

            if r.warnings:
                f.write("【警告（確認推奨）】\n")
                for w in r.warnings:
                    f.write(f"  △ {w}\n")
                f.write("\n")

            if r.info:
                f.write("【情報】\n")
                for i in r.info:
                    f.write(f"  ○ {i}\n")

    # --- サマリーレポート ---
    summary_path = report_dir / "全体サマリー.txt"
    valid_count = sum(1 for r in results if r.is_valid)
    error_count = len(results) - valid_count

    with open(summary_path, "w", encoding="utf-8") as f:
        f.write(f"=== {config.get('year', '')} {config.get('thesis_title', '卒業論文')} チェックサマリー ===\n\n")
        f.write(f"対象人数: {len(results)}名\n")
        f.write(f"合格: {valid_count}名\n")
        f.write(f"要修正: {error_count}名\n\n")

        if error_count > 0:
            f.write("--- 要修正の生徒一覧 ---\n")
            for r in results:
                if not r.is_valid:
                    errors_summary = " / ".join(r.errors[:3])
                    f.write(f"  {r.student.student_id} {r.student.name}: {errors_summary}\n")

    # --- CSV形式のサマリー ---
    csv_path = report_dir / "チェック結果一覧.csv"
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["学籍番号", "氏名", "判定", "総文字数", "エラー数", "警告数", "エラー内容"])
        for r in results:
            writer.writerow([
                r.student.student_id,
                r.student.name,
                "合格" if r.is_valid else "要修正",
                r.total_chars,
                len(r.errors),
                len(r.warnings),
                " / ".join(r.errors),
            ])

    print(f"\nレポート出力先: {report_dir}")
    print(f"  - 個別レポート: {len(results)}件")
    print(f"  - サマリー: 全体サマリー.txt")
    print(f"  - CSV: チェック結果一覧.csv")


# ============================================================
# メイン処理
# ============================================================

def process_student(
    docs_service,
    drive_service,
    student: Student,
    config: dict,
    check_only: bool = False,
) -> CheckResult:
    """1人の生徒のドキュメントを処理する"""
    print(f"\n--- {student.student_id} {student.name} ---")

    try:
        # 1. ドキュメント解析
        print("  ドキュメント読み取り中...")
        structure = extract_document_structure(docs_service, student.doc_id)

        # 2. 構成チェック
        print("  構成チェック中...")
        result = check_structure(structure, config, student)

        # エラー・警告の表示
        for e in result.errors:
            print(f"  ✗ エラー: {e}")
        for w in result.warnings:
            print(f"  △ 警告: {w}")

        if check_only:
            print(f"  判定: {'合格' if result.is_valid else '要修正'}（チェックのみ）")
            return result

        # 3. 書式修正
        print("  書式修正中...")
        fix_formatting(docs_service, student.doc_id, structure, config)

        # 4. PDF出力
        output_cfg = config.get("output", {})
        pdf_dir = output_cfg.get("pdf_output_dir", "output_pdfs")
        filename_fmt = output_cfg.get("filename_format", "{student_id}_{name}.pdf")
        filename = filename_fmt.format(
            student_id=student.student_id, name=student.name
        )
        pdf_path = os.path.join(pdf_dir, filename)

        print("  PDF出力中...")
        export_pdf(drive_service, student.doc_id, pdf_path)
        print(f"  PDF出力完了: {pdf_path}")
        print(f"  判定: {'合格' if result.is_valid else '要修正'}（書式修正済み）")

        return result

    except Exception as e:
        print(f"  ✗ 処理エラー: {e}")
        error_result = CheckResult(student=student)
        error_result.errors.append(f"処理エラー: {e}")
        return error_result


def main():
    parser = argparse.ArgumentParser(
        description="卒業論文 自動構成チェック・書式修正・PDF出力ツール"
    )
    parser.add_argument(
        "--config", default="thesis_config.json", help="設定ファイルのパス"
    )
    parser.add_argument(
        "--check-only", action="store_true", help="チェックのみ実行（修正しない）"
    )
    parser.add_argument(
        "--student", type=str, help="特定の学籍番号の生徒のみ処理"
    )
    parser.add_argument(
        "--report", action="store_true", help="レポートのみ出力（再チェック）"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="ドライラン（API呼び出しなし）"
    )
    args = parser.parse_args()

    # 設定読み込み
    config = load_config(args.config)
    students = load_students(config.get("students_csv", "students.csv"))

    print(f"=== {config.get('year', '')} {config.get('thesis_title', '卒業論文')} 自動チェックツール ===")
    print(f"対象生徒: {len(students)}名")

    # 特定の生徒のみ
    if args.student:
        students = [s for s in students if s.student_id == args.student]
        if not students:
            print(f"エラー: 学籍番号 '{args.student}' の生徒が見つかりません。")
            sys.exit(1)
        print(f"指定生徒: {students[0].student_id} {students[0].name}")

    if args.dry_run:
        print("\n[ドライラン] API呼び出しは行いません。")
        print(f"処理対象: {len(students)}名")
        for s in students:
            print(f"  - {s.student_id} {s.name} (doc_id: {s.doc_id})")
        return

    # Google API 認証
    print("\nGoogle API に接続中...")
    docs_service, drive_service = get_google_services()

    # 全生徒を処理
    results = []
    for i, student in enumerate(students, 1):
        print(f"\n[{i}/{len(students)}]", end="")
        result = process_student(
            docs_service, drive_service, student, config,
            check_only=args.check_only,
        )
        results.append(result)

        # API レート制限対策
        if i < len(students):
            time.sleep(1)

    # レポート生成
    report_dir = config.get("output", {}).get("report_output_dir", "reports")
    generate_report(results, config, report_dir)

    # サマリー表示
    valid = sum(1 for r in results if r.is_valid)
    print(f"\n=== 完了 ===")
    print(f"合格: {valid}/{len(results)}名")
    if valid < len(results):
        print(f"要修正: {len(results) - valid}名")


if __name__ == "__main__":
    main()
