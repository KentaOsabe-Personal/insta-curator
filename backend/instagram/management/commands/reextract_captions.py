"""抽出をやり直す management command。

抽出の項目やプロンプトを変えたとき、またはデモモードのあとで API キーを設定したときに使う。
対象の抽出結果を消してから、同期で抽出し直す。画面には再抽出ボタンを置かない。
"""

from django.core.management.base import BaseCommand, CommandParser

from instagram.caption_extractions import reextract
from instagram.extraction import build_extractor


class Command(BaseCommand):
    help = "抽出結果を消してから、場所を同期で抽出し直す。対象は --all / --model / --prompt-version-below から 1 つ選ぶ。"

    def add_arguments(self, parser: CommandParser) -> None:
        target = parser.add_mutually_exclusive_group(required=True)
        target.add_argument("--all", action="store_true", help="すべての抽出結果をやり直す")
        target.add_argument(
            "--model", help="指定したモデルの結果だけをやり直す（例：ダミーの結果なら fake）"
        )
        target.add_argument(
            "--prompt-version-below",
            type=int,
            metavar="VERSION",
            help="指定したプロンプトのバージョンより古い結果だけをやり直す",
        )

    def handle(self, *args, **options) -> None:
        extractor = build_extractor()
        self.stdout.write(f"抽出に使うモデル: {extractor.model}")
        result = reextract(
            extractor,
            model=options["model"],
            prompt_version_below=options["prompt_version_below"],
        )
        self.stdout.write(f"作り直した件数: {result.reextracted}")
        self.stdout.write(
            f"失敗した件数: {result.failed}（未抽出に戻しました。画面からの抽出で再び対象になります）"
        )
        if result.skipped:
            self.stdout.write(f"画面からの抽出が先に処理した件数: {result.skipped}")
        if result.without_source:
            self.stdout.write(
                f"元の投稿がないため、消しただけの件数: {result.without_source}"
                "（アカウントを登録し直して取得すると、画面からの抽出で対象になります）"
            )
