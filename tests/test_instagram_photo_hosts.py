"""استضافات صورة إنستجرام: لازم يكون فيها مضيف مش بيرفض البوتات.

litterbox بيرجع 500 و0x0.st بيرفض الرفع من البوتات (503) من 25 ديسمبر،
فالقائمة لازم تحتوي على بديل دائم (catbox) وبديل تاني (envs.sh)، وإلا
مسار الحكمة -> إنستجرام بيقف عند أول خطوة.
"""
import unittest

from autovideo.publish import instagram


def _hosts():
    return [u for u, _d, _f in instagram.PHOTO_HOSTS]


class PhotoHostTests(unittest.TestCase):
    def test_the_list_has_a_permanent_host(self):
        hosts = _hosts()
        self.assertTrue(any("catbox.moe/user/api.php" in u for u in hosts), hosts)

    def test_the_list_has_the_envs_sh_fallback(self):
        hosts = _hosts()
        self.assertTrue(any("envs.sh" in u for u in hosts), hosts)

    def test_the_old_hosts_are_still_there(self):
        hosts = _hosts()
        self.assertTrue(any("litterbox" in u for u in hosts), hosts)
        self.assertTrue(any("0x0.st" in u for u in hosts), hosts)

    def test_every_host_is_https_with_a_file_field(self):
        for url, data, field in instagram.PHOTO_HOSTS:
            self.assertTrue(url.startswith("https://"), url)
            self.assertTrue(field, url)
            self.assertIsInstance(data, dict, url)


if __name__ == "__main__":
    unittest.main()
