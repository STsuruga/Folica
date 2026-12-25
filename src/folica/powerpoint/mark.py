"""スライドに貼ったグラフを、後で見つけるための目印。"""

import base64
import hashlib


def graph_mark(graph_id: str) -> str:
    """グラフの id から作る、意味のない8文字。同じ id からは、いつも同じになる。"""
    digest = hashlib.sha256(b"folica-graph:" + graph_id.encode("utf-8", "surrogatepass")).digest()
    return base64.b32encode(digest[:5]).decode("ascii")
