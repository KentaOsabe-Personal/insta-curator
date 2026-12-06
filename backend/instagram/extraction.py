"""LLM との境界。投稿のキャプションとユーザー名から、場所を抽出する。

Instagram との境界（gateway）と同じく、外部 API の型・例外・API キーはこのモジュールの外へ出さない。
LLM に渡すのはキャプションとユーザー名だけにする（ADR 0001）。メモやタブ名は渡さない。
"""

import re
from dataclasses import dataclass
from typing import Literal, Protocol

# プロンプトのバージョン。プロンプトや抽出する項目を変えたら上げる。抽出結果に記録し、やり直しの対象選びに使う。
PROMPT_VERSION = 1

Confidence = Literal["high", "low"]


@dataclass(frozen=True)
class Place:
    """抽出した場所 1 件。分からない項目は None。

    confidence は high（キャプションに明記）か low（ハッシュタグ・ユーザー名・文脈からの推測）。
    """

    name: str | None
    area: str | None
    category: str | None
    confidence: Confidence


@dataclass(frozen=True)
class Refused:
    """モデルが応答を拒否した（refusal）。同じキャプションでやり直しても結果はほぼ変わらない。"""


# 場所の一覧（0 件以上、キャプションに出てくる順）か、refusal。
ExtractionOutcome = tuple[Place, ...] | Refused


class ExtractionFailedError(Exception):
    """API エラー・タイムアウトなどの一時的な失敗。次の機会にやり直す。

    メッセージには API キーや SDK の詳細を含めない。
    """


class CaptionExtractor(Protocol):
    # 抽出結果に記録するモデル名。ダミーの結果はこれで見分ける。
    model: str

    def extract(self, caption: str, username: str) -> ExtractionOutcome:
        """キャプションとユーザー名から場所を抽出する。一時的な失敗は ExtractionFailedError。"""
        ...


_HASHTAG_PATTERN = re.compile(r"#([\w]+)")


class FakeExtractor:
    """API キーがないとき（デモモード）に使う、決まった形のダミーの抽出器。

    ユーザー名から作った場所を 1 件（明記）返し、キャプションにハッシュタグがあれば、
    最初のタグを名前にした場所を 1 件（推測）足す。カードの表示を確かめるためのもの。
    """

    model = "fake"

    def extract(self, caption: str, username: str) -> ExtractionOutcome:
        places = [
            Place(
                name=f"{username} のデモ店",
                area="デモエリア",
                category="デモ",
                confidence="high",
            )
        ]
        hashtag = _HASHTAG_PATTERN.search(caption)
        if hashtag:
            places.append(Place(name=hashtag.group(1), area=None, category=None, confidence="low"))
        return tuple(places)


def build_extractor() -> CaptionExtractor:
    return FakeExtractor()
