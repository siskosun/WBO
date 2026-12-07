from wbo.workspace import init
from wbo.manifest import scan
from wbo.search import search
def test_init_and_manifest(tmp_path):
 w=tmp_path/"ws";init(w);f=w/"inbox/a.md";f.write_text("abc");assert scan(w)["summary"]["new"]==1;f.write_text("def");assert scan(w)["summary"]["modified"]==1;f.unlink();assert scan(w)["summary"]["removed"]==1
def test_chinese_search(tmp_path):
 w=tmp_path/"ws";init(w);(w/"knowledge"/"留存.md").write_text("玩吧用户留存分析");assert search(w,"玩吧留存")
