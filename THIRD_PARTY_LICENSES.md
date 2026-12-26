# 一緒に配っているライブラリとその許諾

Folica 本体は MIT License です([LICENSE](LICENSE))。インストーラーには、下のライブラリが入っています。それぞれの許諾の文は、インストール先の `licenses` フォルダにあります。

| 名前 | 許諾 | 配布元 |
|---|---|---|
| Qt / PySide6 / shiboken6 | **LGPL-3.0** | https://www.qt.io/qt-for-python |
| python-pptx | MIT | https://github.com/scanny/python-pptx |
| XlsxWriter | BSD-2-Clause | https://github.com/jmcnamara/XlsxWriter |
| lxml | BSD-3-Clause | https://lxml.de/ |
| Pillow | MIT-CMU | https://python-pillow.github.io/ |
| pypdf | BSD-3-Clause | https://github.com/py-pdf/pypdf |
| pywin32 | PSF-2.0 | https://github.com/mhammond/pywin32 |
| typing_extensions | PSF-2.0 | https://github.com/python/typing_extensions |
| Python | PSF-2.0 | https://www.python.org/ |
| Tabler Icons | MIT | https://tabler.io/icons |

インストーラーを作るときに使う PyInstaller は GPL-2.0 ですが、まとめたアプリを自由に配れる例外が付いています。

## Qt と PySide6(LGPL-3.0)

手を加えずに使っています。アプリとは別のファイル(インストール先の `_internal\PySide6`)なので、自分で作ったものに差し替えられます。
元のコードは https://download.qt.io/ にあります。許諾の文は [LGPL-3.0](packaging/licenses/LGPL-3.0.txt) と、その土台の [GPL-3.0](packaging/licenses/GPL-3.0.txt) です。
