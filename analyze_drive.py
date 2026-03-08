#!/usr/bin/env python3
"""
Google Takeout Drive データ分析スクリプト

使い方:
  1. Google Takeout (https://takeout.google.com/) で「Googleドライブ」をエクスポート
  2. ダウンロードしたZIPを展開
  3. このスクリプトを実行:
     python analyze_drive.py "展開したフォルダのパス"

  例: python analyze_drive.py "C:/Users/YourName/Downloads/Takeout/ドライブ"

出力:
  - drive_analysis.csv  : 全ファイル一覧（サイズ・更新日・分類付き）
  - drive_summary.txt   : サマリーレポート
"""

import os
import sys
import csv
import json
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict


# === 設定 ===
# HDD移行候補の基準
DAYS_OLD_THRESHOLD = 730       # 2年以上前のファイル → 移行候補
LARGE_FILE_MB = 50             # 50MB以上 → 移行候補
# ドライブに残す基準
KEEP_EXTENSIONS = {
    ".gdoc", ".gsheet", ".gslides", ".gform", ".gdraw",  # Google形式
    ".url", ".webloc",  # リンク
}
RECENT_DAYS = 180  # 半年以内にアクセス → ドライブ残留


def get_file_info(filepath):
    """ファイルのメタデータを取得"""
    stat = os.stat(filepath)
    return {
        "path": filepath,
        "name": os.path.basename(filepath),
        "extension": Path(filepath).suffix.lower(),
        "size_bytes": stat.st_size,
        "size_mb": round(stat.st_size / (1024 * 1024), 2),
        "modified": datetime.fromtimestamp(stat.st_mtime),
    }


def classify_file(info, now):
    """ファイルを分類する"""
    ext = info["extension"]
    age_days = (now - info["modified"]).days
    size_mb = info["size_mb"]

    # Google形式のファイルはDriveに残す（HDD移行しても使えない）
    if ext in KEEP_EXTENSIONS:
        return "KEEP", "Google形式ファイル（Drive専用）"

    reasons = []

    # 移行候補の判定
    if age_days > DAYS_OLD_THRESHOLD:
        reasons.append(f"{age_days}日前（{DAYS_OLD_THRESHOLD}日超過）")
    if size_mb > LARGE_FILE_MB:
        reasons.append(f"{size_mb}MB（{LARGE_FILE_MB}MB超過）")

    if reasons:
        return "MIGRATE", " / ".join(reasons)

    # 最近のファイルはDriveに残す
    if age_days < RECENT_DAYS:
        return "KEEP", f"最近のファイル（{age_days}日前）"

    return "REVIEW", f"手動確認推奨（{age_days}日前, {size_mb}MB）"


def scan_directory(root_path):
    """ディレクトリを再帰スキャンしてファイル情報を収集"""
    files = []
    errors = []

    for dirpath, dirnames, filenames in os.walk(root_path):
        for filename in filenames:
            filepath = os.path.join(dirpath, filename)
            try:
                info = get_file_info(filepath)
                # Takeout内の相対パスを保持
                info["relative_path"] = os.path.relpath(filepath, root_path)
                files.append(info)
            except (PermissionError, OSError) as e:
                errors.append(f"スキップ: {filepath} ({e})")

    return files, errors


def analyze(root_path):
    """メイン分析処理"""
    now = datetime.now()
    print(f"スキャン中: {root_path}")
    print("=" * 60)

    files, errors = scan_directory(root_path)

    if not files:
        print("ファイルが見つかりませんでした。パスを確認してください。")
        return

    # 分類
    results = []
    for info in files:
        category, reason = classify_file(info, now)
        results.append({
            **info,
            "category": category,
            "reason": reason,
        })

    # --- CSV出力 ---
    csv_path = os.path.join(os.getcwd(), "drive_analysis.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([
            "分類", "判定理由", "ファイル名", "拡張子",
            "サイズ(MB)", "更新日", "パス"
        ])
        for r in sorted(results, key=lambda x: (x["category"], -x["size_bytes"])):
            writer.writerow([
                r["category"],
                r["reason"],
                r["name"],
                r["extension"],
                r["size_mb"],
                r["modified"].strftime("%Y-%m-%d"),
                r["relative_path"],
            ])

    # --- サマリー ---
    stats = defaultdict(lambda: {"count": 0, "size": 0})
    ext_stats = defaultdict(lambda: {"count": 0, "size": 0})

    for r in results:
        cat = r["category"]
        stats[cat]["count"] += 1
        stats[cat]["size"] += r["size_bytes"]

        ext = r["extension"] or "(なし)"
        ext_stats[ext]["count"] += 1
        ext_stats[ext]["size"] += r["size_bytes"]

    total_size = sum(r["size_bytes"] for r in results)
    total_count = len(results)

    summary_lines = []
    summary_lines.append("=" * 60)
    summary_lines.append("Google Drive 整理分析レポート")
    summary_lines.append(f"分析日時: {now.strftime('%Y-%m-%d %H:%M')}")
    summary_lines.append(f"対象: {root_path}")
    summary_lines.append("=" * 60)
    summary_lines.append("")
    summary_lines.append(f"総ファイル数: {total_count}")
    summary_lines.append(f"総サイズ: {total_size / (1024**3):.2f} GB")
    summary_lines.append("")

    summary_lines.append("--- 分類別 ---")
    labels = {
        "MIGRATE": "HDD移行候補",
        "KEEP": "Driveに残す",
        "REVIEW": "要手動確認",
    }
    for cat in ["MIGRATE", "KEEP", "REVIEW"]:
        s = stats[cat]
        pct = (s["count"] / total_count * 100) if total_count else 0
        size_gb = s["size"] / (1024**3)
        summary_lines.append(
            f"  {labels[cat]:12s}: {s['count']:>6} 件 ({pct:5.1f}%) / {size_gb:.2f} GB"
        )

    summary_lines.append("")
    summary_lines.append("--- 拡張子別 TOP 15（サイズ順）---")
    sorted_ext = sorted(ext_stats.items(), key=lambda x: -x[1]["size"])[:15]
    for ext, s in sorted_ext:
        size_mb = s["size"] / (1024**2)
        summary_lines.append(f"  {ext:10s}: {s['count']:>6} 件 / {size_mb:>10.1f} MB")

    summary_lines.append("")
    summary_lines.append("--- 移行候補 TOP 20（サイズ順）---")
    migrate_files = sorted(
        [r for r in results if r["category"] == "MIGRATE"],
        key=lambda x: -x["size_bytes"]
    )[:20]
    for r in migrate_files:
        summary_lines.append(
            f"  [{r['size_mb']:>8.1f} MB] {r['modified'].strftime('%Y-%m-%d')} {r['relative_path']}"
        )

    summary_text = "\n".join(summary_lines)
    print(summary_text)

    summary_path = os.path.join(os.getcwd(), "drive_summary.txt")
    with open(summary_path, "w", encoding="utf-8") as f:
        f.write(summary_text)

    print()
    print(f"詳細CSV: {csv_path}")
    print(f"サマリー: {summary_path}")

    if errors:
        print(f"\n{len(errors)} 件のファイルをスキップしました（権限エラー等）")


def main():
    if len(sys.argv) < 2:
        print("使い方: python analyze_drive.py <Takeout展開フォルダのパス>")
        print()
        print('例: python analyze_drive.py "C:/Users/YourName/Downloads/Takeout/ドライブ"')
        sys.exit(1)

    root_path = sys.argv[1]

    if not os.path.isdir(root_path):
        print(f"エラー: フォルダが見つかりません: {root_path}")
        sys.exit(1)

    analyze(root_path)


if __name__ == "__main__":
    main()
