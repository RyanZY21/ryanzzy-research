"""Browser tests for the Ryanzzy research website (ryantey2003).

Run from the repository root:  python3 -m unittest discover -s tests -v
Needs:  pip3 install cryptography playwright  &&  python3 -m playwright install chromium

The tests build their own encrypted test data with a test password in a temporary folder;
they never read or change the real data/ files. The world map file (assets/) is copied in as it is.
"""
import base64
import functools
import gzip
import hashlib
import http.server
import json
import os
import shutil
import tempfile
import threading
import unittest

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RT2003 = "ryantey2003"
PASSWORD = "test-Password-2026"
ITEMS = [
    {"id": "t-li", "title": "碳酸锂价格周评", "type": "price", "sector": "ess", "summary": "碳酸锂现货", "date": "2026-12-08", "region": ["中国"]},
    {"id": "t-sys", "title": "储能系统集成商出货", "type": "report", "sector": "ess", "summary": "PCS 与电池舱", "date": "2026-12-07", "region": ["欧洲"]},
    {"id": "t-aidc", "title": "AIDC 备电方案", "type": "note", "sector": "ess", "summary": "数据中心储能", "date": "2026-12-06"},
    {"id": "t-power", "title": "电力现货价差", "type": "note", "sector": "ess", "summary": "电力市场与电价", "date": "2026-12-05"},
    {"id": "t-pv", "title": "TOPCon 组件 FOB", "type": "price", "sector": "pv", "summary": "组件出口价", "date": "2026-12-04", "region": ["印度", "东南亚"]},
    {"id": "t-meet", "title": "客户拜访小结", "type": "meeting", "sector": "pvess", "summary": "会议", "date": "2026-11-20", "region": ["印尼"]},
]


def b64(x):
    return base64.b64encode(x).decode()


PAGE_HTML = "<!DOCTYPE html><title>t</title><p id=m>拆解台测试页</p><script>document.getElementById('m').textContent += ' ok'</script>"


def make_data(folder, page=False):
    """Write data/ in the same format as tools/build_site_ryantey2003.py, with PASSWORD (and a whole page when page=True)."""
    raw, salt, wrap_iv, iv = os.urandom(32), os.urandom(16), os.urandom(12), os.urandom(12)
    kek = hashlib.pbkdf2_hmac("sha256", PASSWORD.encode(), salt, 600000, 32)
    key = {"generator": RT2003 + "-research-site", "v": 1, "kid": "testkid00001", "kdf": "PBKDF2-SHA256", "iter": 600000,
           "salt": b64(salt), "wrapIv": b64(wrap_iv), "wrapped": b64(AESGCM(kek).encrypt(wrap_iv, raw, None))}
    plain = json.dumps({"generator": RT2003 + "-research-site", "exported_at": "2026-12-10T00:00:00+00:00",
                        "count": len(ITEMS), "items": ITEMS}, ensure_ascii=False).encode()
    box = {"generator": RT2003 + "-research-site", "v": 1, "kid": key["kid"], "iv": b64(iv),
           "ct": b64(AESGCM(raw).encrypt(iv, gzip.compress(plain), None))}
    os.makedirs(os.path.join(folder, "data"), exist_ok=True)
    with open(os.path.join(folder, "data", "key_" + RT2003 + ".json"), "w") as f:
        json.dump(key, f)
    with open(os.path.join(folder, "data", "library_" + RT2003 + ".enc"), "w") as f:
        json.dump(box, f)
    if page:
        piv = os.urandom(12)
        with open(os.path.join(folder, "data", "page_storage-teardown_" + RT2003 + ".enc"), "w") as f:
            json.dump({"generator": RT2003 + "-research-site", "v": 1, "kid": key["kid"], "iv": b64(piv),
                       "ct": b64(AESGCM(raw).encrypt(piv, gzip.compress(PAGE_HTML.encode()), None))}, f)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server:
    def __init__(self, folder):
        handler = functools.partial(QuietHandler, directory=folder)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = "http://127.0.0.1:%d/index.html" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.empty, cls.nomap = tempfile.mkdtemp(), tempfile.mkdtemp(), tempfile.mkdtemp()
        for d in (cls.tmp, cls.empty, cls.nomap):
            shutil.copy(os.path.join(ROOT, "index.html"), d)
        for d in (cls.tmp, cls.empty):
            shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(d, "assets"))
        make_data(cls.tmp, page=True)
        make_data(cls.nomap)
        cls.srv, cls.srv_empty, cls.srv_nomap = Server(cls.tmp), Server(cls.empty), Server(cls.nomap)
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        for srv in (cls.srv, cls.srv_empty, cls.srv_nomap):
            srv.close()
        for d in (cls.tmp, cls.empty, cls.nomap):
            shutil.rmtree(d)

    def page(self, width=1440, height=900):
        p = self.browser.new_page(viewport={"width": width, "height": height})
        p.errors = []
        p.on("pageerror", lambda e: p.errors.append(str(e)))
        return p

    def unlock(self, p, password=PASSWORD):
        p.fill("#pw", password)
        p.press("#pw", "Enter")
        p.wait_for_timeout(2500)

    def test_wrong_password(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p, "wrong-password-xx")
        self.assertIn("密码不对", p.inner_text("#lockMsg"))
        self.assertFalse(p.is_visible("#app"))
        self.assertEqual(p.errors, [])

    def test_unlock_and_storage_chain(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        self.assertTrue(p.is_visible("#app"))
        self.assertIn("6", p.inner_text("#stats"))
        view = p.inner_text("#view")
        # AIDC and 电力 sit right after 系统集成 in the storage chain
        i_sys = view.find("系统集成")
        i_aidc, i_power, i_tender = view.find("AIDC", i_sys), view.find("电力", i_sys), view.find("招标与项目", i_sys)
        self.assertTrue(0 <= i_sys < i_aidc < i_power < i_tender, view[:600])
        p.goto(self.srv.url + "#/n/ess:aidc"); p.wait_for_timeout(500)
        self.assertIn("AIDC 备电方案", p.inner_text("#view"))
        p.goto(self.srv.url + "#/n/ess:power"); p.wait_for_timeout(500)
        self.assertIn("电力现货价差", p.inner_text("#view"))
        self.assertEqual(p.errors, [])

    def test_search(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        p.goto(self.srv.url + "#/q/" + "碳酸锂"); p.wait_for_timeout(500)
        text = p.inner_text("#view")
        self.assertIn("碳酸锂价格周评", text)
        self.assertNotIn("TOPCon 组件 FOB", text)

    def test_mobile_has_no_sideways_scroll(self):
        p = self.page(390); p.goto(self.srv.url)
        self.unlock(p)
        overflow = p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(overflow, 1)

    def test_home_panel(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        nav = p.inner_text("#nav")
        for label in ("01", "资料库首页", "光伏产业链", "储能产业链", "国家与地区", "价格数据"):
            self.assertIn(label, nav)
        self.assertEqual(p.inner_text(".rz2003-kpi b >> nth=0"), "6")
        self.assertEqual(p.inner_text(".rz2003-kpi b >> nth=3"), "5")  # 中国 印度 印尼 + 东南亚 欧洲
        self.assertEqual(p.inner_text(".rz2003-kpi b >> nth=4"), "5")  # dated within 7 days of the sync
        self.assertIn("光储从原料到终端", p.inner_text("#view"))
        self.assertGreater(p.locator(".rz2003-mapbox path[data-i]").count(), 150)
        self.assertIn("t1", p.get_attribute('.rz2003-mapbox path[data-i="CHN"] >> nth=0', "class"))
        self.assertEqual(p.get_attribute('.rz2003-mapbox path[data-i="VNM"]', "class"), "tr")  # only its region 东南亚
        self.assertIsNone(p.get_attribute('.rz2003-mapbox path[data-i="RUS"]', "class"))
        self.assertTrue(p.get_attribute("#ask", "href").startswith("https://claude.ai/"))
        self.assertEqual(p.errors, [])

    def test_aidc_in_directory(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        nav = p.inner_text("#nav")
        i_ess, i_aidc, i_other = nav.find("储能产业链"), nav.find("AIDC"), nav.find("未归入环节")
        self.assertTrue(0 <= i_ess < i_aidc < i_other, nav)
        p.click('#nav a[href="#/n/ess:aidc"]'); p.wait_for_timeout(400)
        self.assertIn("AIDC 备电方案", p.inner_text("#view"))
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/n/ess:aidc")
        p.goto(self.srv.url + "#/n/ess:power"); p.wait_for_timeout(400)
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/c/ess")
        self.assertEqual(p.errors, [])

    def test_teardown_platform_page(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        nav = p.inner_text("#nav")
        i_ess, i_td, i_aidc = nav.find("储能产业链"), nav.find("储能拆解平台"), nav.find("AIDC")
        self.assertTrue(0 <= i_ess < i_td < i_aidc, nav)
        self.assertEqual(p.get_attribute(".rz2003-flowbox .hd a", "href"), "#/p/storage-teardown")
        p.click('#nav a[href="#/p/storage-teardown"]'); p.wait_for_timeout(800)
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/p/storage-teardown")
        self.assertIn("allow-scripts", p.get_attribute("#pageFrame iframe", "sandbox"))
        self.assertNotIn("allow-same-origin", p.get_attribute("#pageFrame iframe", "sandbox"))
        self.assertEqual(p.frame_locator("#pageFrame iframe").locator("#m").inner_text(), "拆解台测试页 ok")
        with p.context.expect_page() as info:  # 新窗口打开：同样放在沙盒里
            p.click("#pageOpen")
        w = info.value; w.wait_for_load_state()
        self.assertNotIn("allow-same-origin", w.get_attribute("iframe", "sandbox"))
        self.assertEqual(w.frame_locator("iframe").locator("#m").inner_text(), "拆解台测试页 ok")
        self.assertEqual(w.evaluate("document.title"), "储能拆解平台")
        w.close()
        p.goto(self.srv.url + "#/c/ess"); p.wait_for_timeout(400)
        self.assertIn("储能拆解平台", p.inner_text(".rz2003-pagecard"))
        self.assertEqual(p.errors, [])

    def test_map_click_and_region_pages(self):
        p = self.page(); p.goto(self.srv.url)
        self.unlock(p)
        p.click('.rz2003-mapbox path[data-i="IND"]'); p.wait_for_timeout(400)
        self.assertEqual(p.evaluate("location.hash"), "#/g/IND")
        self.assertIn("TOPCon 组件 FOB", p.inner_text("#view"))
        p.goto(self.srv.url + "#/g/VNM"); p.wait_for_timeout(400)
        self.assertIn("TOPCon 组件 FOB", p.inner_text("#view"))  # reached through 东南亚
        p.goto(self.srv.url + "#/g"); p.wait_for_timeout(400)
        view = p.inner_text("#view")
        self.assertIn("东南亚", view)
        self.assertIn("印度", view)
        self.assertEqual(p.get_attribute('#nav a[aria-current="page"]', "href"), "#/g")
        self.assertEqual(p.errors, [])

    def test_mobile_menu(self):
        p = self.page(390, 844); p.goto(self.srv.url)
        self.unlock(p)
        self.assertLess(p.locator("#side").bounding_box()["x"], -100)
        p.click("#menuBtn"); p.wait_for_timeout(400)
        self.assertGreaterEqual(p.locator("#side").bounding_box()["x"], -1)
        p.click('#nav a[href="#/c/ess"]'); p.wait_for_timeout(500)
        self.assertIn("储能产业链", p.inner_text("#view"))
        self.assertLess(p.locator("#side").bounding_box()["x"], -100)
        self.assertEqual(p.errors, [])

    def test_works_without_map_file(self):
        p = self.page(); p.goto(self.srv_nomap.url)
        self.unlock(p)
        self.assertTrue(p.is_visible("#app"))
        self.assertIn("地图文件没读到", p.inner_text("#view"))
        p.goto(self.srv_nomap.url + "#/p/storage-teardown"); p.wait_for_timeout(600)
        self.assertIn("还没加密上传", p.inner_text("#view"))
        p.goto(self.srv_nomap.url + "#/g/中国"); p.wait_for_timeout(400)
        self.assertIn("碳酸锂价格周评", p.inner_text("#view"))

    def test_notice_when_no_data_yet(self):
        p = self.page(); p.goto(self.srv_empty.url); p.wait_for_timeout(800)
        self.assertIn("资料还没上传", p.inner_text("#lockMsg"))


if __name__ == "__main__":
    unittest.main()
