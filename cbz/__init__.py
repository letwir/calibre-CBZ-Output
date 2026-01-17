#!python3
# -------------------------
# CBZ Output Plugin 改変版
# -------------------------

# Calibre付属のzipfile. 圧縮未対応なのでzipfileをインポートする。
#from calibre.utils import zipfile
from zipfile import ZipFile, ZIP_DEFLATED

import os   # ディレクトリ操作用
import re   # ファイル名検索用
from subprocess import run  # 画像最適化用コマンド実行
from subprocess import DEVNULL  # 標準出力破棄用

# Calibreの出力フォーマットプラグイン基底クラス
from calibre.customize.conversion import OutputFormatPlugin
# 一時ディレクトリ作成用ユーティリティ
from calibre.ptempfile import TemporaryDirectory
__license__ = 'GPL v3'
__copyright__ = 'Mars, Hu, (2025) letwir'
# -----
'''
パターンを事前コンパイル
# EPUB内の画像ファイル名はimage\001.jpeg, image_rsrcB9G.gif, OEBPS\rsrcA0X5.pngなど末尾の桁が異なる。
# 桁を揃えるため、正規表現で末尾を抽出する。
# 例: image_00RT, rsrc00RT, 00RT, 0CGG, 123 など
'''
PATTERN = re.compile(r'(rsrc|images?[_-]?rsrc|images?|index)[/_-]?([0-9A-Za-z]+)[_-]?(.*)$')
# CBZ出力プラグイン本体
class CBZOutput(OutputFormatPlugin):
    '''
    CBZ Output Plugin for Calibre
    Modified by letwir
    2025-01-15 Version 0.0.7
    '''
    file_type = "cbz"
    commit_name = "cbz_output"
    name = "CBZ Output"  # プラグイン名
    author = "Mars, Hu, Modified by RaspNAS"  # 作者
    version = (0, 0, 7)  # バージョン
    file_type = "cbz"    # 出力ファイル拡張子
    commit_name = "cbz_output"  # Calibre用コミット名
    #------------------------------------------------------
    def expand_oldfilename(self, filename: str, pad_width: int, match=PATTERN) -> str:
        '''末尾の英数字部分を抽出。
        ファイル名のうち、拡張子は不要。ディレクトリ名は保持。'''
        base = os.path.splitext(os.path.basename(filename))[0]
        m = match.search(base)
        if not m:
            return base.zfill(pad_width)    # マッチしない場合はそのままゼロ埋めして返す。
        # group(2)で[0-9A-Za-z]+のみ抽出。
        if m.group(2):  # メイン: xxxx_0001.ext
            if m.group(3):  # 末尾検出: xxxx_0001_01
                return m.group(2).zfill(pad_width) + m.group(3).zfill(pad_width)
            return m.group(2).zfill(pad_width)
        elif m.group(1):    # サブ - group(2)が無い場合
            return m.group(1).zfill(pad_width)

    # ----- メインコードはclass内のdef convert内に書くことで動く。 -----
    def convert(self, oeb_book, output_path, input_plugin, opts, log):
        # CBZ(zip)ファイルを作成（圧縮レベル最大）
        # ZipFile(出力先, 書き込みモード, 圧縮方法, 圧縮率)
        cbz = ZipFile(
            output_path,
            mode="w",
            compression=ZIP_DEFLATED,
            compresslevel=9
        )
        # 画像一時展開用ディレクトリを作成
        with TemporaryDirectory('_img_extract_') as tdir:
            # OEBブック内からmanifestを読み込み、画像リソースのある行のみ抽出
            image_items = [
                item for item in oeb_book.manifest 
                if item.media_type.startswith('image')
                ]
            pad_files: int = len(str(len(image_items))) + 1  # 桁数=ファイル数の文字列数+1
            page_num = 1
            # PATTERNにマッチする画像が一つでもあればソートする（マッチしない場合はそのまま）
            #if any(PATTERN.search(os.path.splitext(os.path.basename(it.href))[0]) for it in image_items):
            image_items.sort(
                key=lambda x: self.expand_oldfilename(
                    x.href,
                    pad_width=pad_files + 4,    # 最低'cover'の五文字となる+4
                )
            )
            for item in image_items:
                ext = os.path.splitext(item.href)[1]
                base = os.path.splitext(os.path.basename(item.href))[0]
                # cover画像は常に00...拡張子でリネーム
                if base.lower() == 'cover' or base.lower() == 'cover1':
                    filename_new = f'{0:0{pad_files}d}{ext}'
                else:
                    # それ以外は連番でリネーム
                    filename_new = f'{page_num:0{pad_files}d}{ext}'
                    page_num += 1
                oeb_book.logger.info(f"Processing image: {item.href} -> {filename_new}")
                # 画像データを書き出し
                # 元のデータは書き込み不可なので新しいfilename_newへwriteしてアーカイブに書き込む
                tmp_file = os.path.join(tdir, filename_new)
                with open(tmp_file, "wb") as binary_file:
                    binary_file.write(item.data)
                # Windowsでのコンソールウィンドウ非表示設定
                if os.name == 'nt':
                    import subprocess
                    startupinfo = subprocess.STARTUPINFO()
                    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    startupinfo.wShowWindow = subprocess.SW_HIDE
                else:
                    startupinfo = None
                # 画像最適化処理
                ## PNG最適化処理 - cargo install oxipng でインストール可能
                if ext.lower() == '.png':
                    try:
                        result_cmd = run([
                            "oxipng", "-o", "max", "--strip", "all", 
                            "--force", str(tmp_file)
                            ],
                            check=True,
                            text=True,
                            shell=True,
                            startupinfo=startupinfo)
                        if result_cmd.returncode == 0:
                            oeb_book.logger.info("\tPNG optimized!")
                        else:
                            oeb_book.logger.debug(result_cmd.stderr, result_cmd.stdout)
                    except Exception:
                        oeb_book.logger.info("\tPNG optimization failed.")
                        pass
                # JPEG最適化処理 - jpegtranが必要
                if ext.lower() == '.jpg' or ext.lower() == '.jpeg':
                    try:
                        result_cmd = run([
                                "jpegtran", "-copy", "none",
                                "-optimize",
                                "-outfile", str(tmp_file), str(tmp_file)
                                ],
                            check=True,
                            text=True,
                            shell=True,
                            startupinfo=startupinfo)
                        if result_cmd.returncode == 0:
                            oeb_book.logger.info("\tjpeg optimized!")
                        else:
                            oeb_book.logger.debug(result_cmd.stderr, result_cmd.stdout)
                    except Exception:
                        oeb_book.logger.info("\tJPEG optimization failed.")
                        pass
                # CBZ(zip)に画像を追加。zipfileオブジェクト(入れたいファイルパス, アーカイブ内の名前)
                cbz.write(
                    tmp_file, 
                    filename_new, 
                    compress_type=ZIP_DEFLATED, 
                    compresslevel=9
                    )
        cbz.close()

