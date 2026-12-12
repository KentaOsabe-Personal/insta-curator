"""iOS の「ショートカット」アプリに取り込む insta-curator.shortcut を作る（infra/app/README.md の「起動と停止（iOS から）」）。

署名の前のファイルを作り、macOS の shortcuts コマンドで署名する。署名していないファイルは iOS と macOS に取り込めない。
GitHub のトークンはファイルに入れない。取り込むときに、ショートカットのアプリが聞いてくる（読み込みの質問）。

使い方（macOS で、リポジトリのルートから）：
    python3 infra/ios/build_shortcut.py
"""

from __future__ import annotations

import plistlib
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

REPO = "KentaOsabe-Personal/insta-curator"
WORKFLOW = "toggle-app.yml"
DISPATCH_URL = f"https://api.github.com/repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches"
RUNS_PAGE_URL = f"https://github.com/{REPO}/actions/workflows/{WORKFLOW}"
TOKEN_VARIABLE = "トークン"
OUTPUT = Path(__file__).resolve().parent / "insta-curator.shortcut"

# テキストの中に変数を差し込む位置の印
PLACEHOLDER = "￼"


def new_uuid() -> str:
    return str(uuid.uuid4()).upper()


def utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def token_string(text: str, attachments: list[dict] | None = None) -> dict:
    """テキスト。attachments は、text の中の PLACEHOLDER に順に差し込む変数。"""
    by_range = {}
    attachments = list(attachments or [])
    position = 0
    for char in text:
        if char == PLACEHOLDER:
            by_range[f"{{{position}, 1}}"] = attachments.pop(0)
        position += utf16_len(char)
    assert not attachments, "PLACEHOLDER の数と変数の数が合わない"
    return {
        "Value": {"string": text, "attachmentsByRange": by_range},
        "WFSerializationType": "WFTextTokenString",
    }


def named_variable(name: str) -> dict:
    return {"Type": "Variable", "VariableName": name}


def action_output(action_uuid: str, output_name: str) -> dict:
    return {"Type": "ActionOutput", "OutputUUID": action_uuid, "OutputName": output_name}


def attachment(value: dict) -> dict:
    return {"Value": value, "WFSerializationType": "WFTextTokenAttachment"}


def text_item(key: str, value: dict) -> dict:
    return {"WFItemType": 0, "WFKey": token_string(key), "WFValue": value}


def dictionary_item(key: str, items: list[dict]) -> dict:
    return {
        "WFItemType": 1,
        "WFKey": token_string(key),
        "WFValue": {"Value": dictionary(items), "WFSerializationType": "WFDictionaryFieldValue"},
    }


def dictionary(items: list[dict]) -> dict:
    return {
        "Value": {"WFDictionaryFieldValueItems": items},
        "WFSerializationType": "WFDictionaryFieldValue",
    }


def action(identifier: str, **parameters) -> dict:
    return {
        "WFWorkflowActionIdentifier": f"is.workflow.actions.{identifier}",
        "WFWorkflowActionParameters": parameters,
    }


def dispatch(enabled: str, label: str) -> list[dict]:
    """toggle-app.yml を enabled で動かし、応答をそのまま表示する。"""
    request = new_uuid()
    headers = [
        text_item("Accept", token_string("application/vnd.github+json")),
        text_item(
            "Authorization",
            token_string(f"Bearer {PLACEHOLDER}", [named_variable(TOKEN_VARIABLE)]),
        ),
        text_item("X-GitHub-Api-Version", token_string("2022-11-28")),
    ]
    body = [
        text_item("ref", token_string("main")),
        dictionary_item("inputs", [text_item("enabled", token_string(enabled))]),
    ]
    return [
        action(
            "downloadurl",
            UUID=request,
            WFURL=DISPATCH_URL,
            WFHTTPMethod="POST",
            ShowHeaders=True,
            WFHTTPHeaders=dictionary(headers),
            WFHTTPBodyType="JSON",
            WFJSONValues=dictionary(body),
        ),
        action(
            "showresult",
            Text=token_string(
                f"{label}を頼んだ。{PLACEHOLDER}",
                [action_output(request, "URL の内容")],
            ),
        ),
    ]


def build() -> dict:
    token_text = new_uuid()
    page_url = new_uuid()
    menu = new_uuid()

    def menu_item(title: str) -> dict:
        return action(
            "choosefrommenu",
            GroupingIdentifier=menu,
            WFControlFlowMode=1,
            WFMenuItemTitle=title,
        )

    actions = [
        # 0：トークン（取り込むときに聞かれる。下の WFWorkflowImportQuestions の ActionIndex）
        action("gettext", UUID=token_text, WFTextActionText=""),
        action(
            "setvariable",
            WFVariableName=TOKEN_VARIABLE,
            WFInput=attachment(action_output(token_text, "テキスト")),
        ),
        action(
            "choosefrommenu",
            GroupingIdentifier=menu,
            WFControlFlowMode=0,
            WFMenuPrompt="insta-curator",
            WFMenuItems=["起動", "停止", "状態"],
        ),
        menu_item("起動"),
        *dispatch("true", "起動"),
        menu_item("停止"),
        *dispatch("false", "停止"),
        menu_item("状態"),
        # public のリポジトリなので、Actions の実行の一覧はサインインしなくても見られる
        action("url", UUID=page_url, WFURLActionURL=RUNS_PAGE_URL),
        action("openurl", WFInput=attachment(action_output(page_url, "URL"))),
        action("choosefrommenu", GroupingIdentifier=menu, WFControlFlowMode=2),
    ]

    return {
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowClientVersion": "2302.0.4",
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 463140863, "WFWorkflowIconGlyphNumber": 59511},
        "WFWorkflowTypes": [],
        "WFWorkflowInputContentItemClasses": [],
        "WFWorkflowHasShortcutInputVariables": False,
        "WFQuickActionSurfaces": [],
        "WFWorkflowImportQuestions": [
            {
                "ActionIndex": 0,
                "Category": "Parameter",
                "ParameterKey": "WFTextActionText",
                "DefaultValue": "",
                "Text": "GitHub の fine-grained token（github_pat_ で始まる）を貼る",
            }
        ],
        "WFWorkflowActions": actions,
    }


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        unsigned = Path(tmp) / "insta-curator.shortcut"
        with unsigned.open("wb") as f:
            plistlib.dump(build(), f, fmt=plistlib.FMT_BINARY)
        result = subprocess.run(
            ["shortcuts", "sign", "--mode", "anyone", "--input", str(unsigned), "--output", str(OUTPUT)],
            capture_output=True,
            text=True,
        )
    if result.returncode != 0 or not OUTPUT.exists():
        sys.exit(f"署名に失敗した：{result.stderr.strip()}")
    print(f"作った：{OUTPUT}")


if __name__ == "__main__":
    main()
