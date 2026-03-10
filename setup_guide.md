# 卒業論文 自動チェック・書式修正ツール セットアップガイド

## 概要

209名の生徒の卒業論文（Googleドキュメント）に対して、以下を自動で行うツールです：

1. **構成チェック** - 必須セクション（はじめに、本文、おわりに、参考文献等）の有無を確認
2. **書式修正** - フォント、文字サイズ、行間、余白、字下げ等を統一
3. **PDF出力** - 書式修正後のドキュメントをPDFとして一括ダウンロード

---

## 1. 事前準備

### Python のインストール

Python 3.10 以上が必要です。

```bash
python --version
```

### Google Cloud プロジェクトの設定

1. [Google Cloud Console](https://console.cloud.google.com/) にアクセス
2. 新しいプロジェクトを作成（例: `thesis-formatter`）
3. 以下のAPIを有効化:
   - **Google Docs API**
   - **Google Drive API**
4. 「認証情報」→「認証情報を作成」→「OAuthクライアントID」
   - アプリケーションの種類: **デスクトップアプリ**
   - 作成後、JSONファイルをダウンロード
5. ダウンロードしたファイルを `credentials.json` としてプロジェクトルートに配置

### ライブラリのインストール

```bash
pip install -r requirements.txt
```

---

## 2. 生徒リストの準備

`students.csv` を作成してください（`students_sample.csv` を参考）:

```csv
学籍番号,氏名,GoogleドキュメントURL
10001,山田太郎,https://docs.google.com/document/d/abc123/edit
10002,鈴木花子,https://docs.google.com/document/d/def456/edit
```

**重要**: 各生徒のGoogleドキュメントに対して、credentials.json のGoogleアカウントに「閲覧者」以上の権限が必要です。全ドキュメントを共有フォルダに入れるか、サービスアカウントを使用することを推奨します。

---

## 3. 構成の設定

`thesis_config.json` を編集して、卒業論文の構成を定義します。

### セクション設定の例

```json
{
    "sections": [
        { "title": "表紙", "required": true, "heading_level": 0 },
        { "title": "はじめに", "required": true, "heading_level": 1, "min_chars": 200 },
        { "title": "研究背景", "required": true, "heading_level": 1, "min_chars": 500 },
        { "title": "おわりに", "required": true, "heading_level": 1, "min_chars": 200 },
        { "title": "参考文献", "required": true, "heading_level": 1 }
    ]
}
```

### 書式設定の例

```json
{
    "format_rules": {
        "title_font_size": 24,
        "heading1_font_size": 18,
        "body_font_size": 10.5,
        "font_family": "ＭＳ 明朝",
        "heading_font_family": "ＭＳ ゴシック",
        "line_spacing": 2.0,
        "indent_first_line": true
    }
}
```

---

## 4. 使い方

### チェックのみ（ドキュメントは変更しない）

```bash
python thesis_formatter.py --check-only
```

### 特定の生徒だけチェック

```bash
python thesis_formatter.py --check-only --student 10001
```

### 書式修正 + PDF出力（全生徒）

```bash
python thesis_formatter.py
```

### ドライラン（APIを呼ばずに設定確認）

```bash
python thesis_formatter.py --dry-run
```

---

## 5. 出力ファイル

実行後、以下のファイルが生成されます：

```
output_pdfs/
  ├── 10001_山田太郎_卒業論文.pdf
  ├── 10002_鈴木花子_卒業論文.pdf
  └── ...

reports/
  ├── 全体サマリー.txt          # 全生徒の合否一覧
  ├── チェック結果一覧.csv       # CSV形式の一覧
  ├── 10001_山田太郎_チェック結果.txt
  ├── 10002_鈴木花子_チェック結果.txt
  └── ...
```

---

## 6. 推奨ワークフロー

1. **まず `--check-only` で全員をチェック** → レポートを確認
2. **生徒に修正を依頼**（レポートを共有）
3. **再チェック後、問題なければ書式修正+PDF出力を実行**
4. 完成したPDFを確認して提出

---

## トラブルシューティング

| 問題 | 対処 |
|------|------|
| `credentials.json が見つかりません` | Google Cloud Console からOAuth認証情報をダウンロードし、プロジェクトルートに配置 |
| `権限エラー` | 生徒のGoogleドキュメントが自分のアカウントと共有されているか確認 |
| `APIレート制限` | 大量処理時は `time.sleep` の値を増やす（thesis_formatter.py 内） |
| `フォントが反映されない` | Google Docs で利用可能なフォント名を確認（「ＭＳ 明朝」等は全角） |
