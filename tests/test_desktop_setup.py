import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from desktop_setup import inspect, locate_mia, media_tools


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        env = patch.dict(os.environ, {'NDUA_TOOLS': '', 'NDUA_MIACODE': '', 'PATH': ''})
        env.start()
        self.addCleanup(env.stop)

    def touch(self, path):
        path = self.home / path
        path.parent.mkdir(exist_ok=True, parents=True)
        path.touch()
        return path

    def test_launcher_and_app(self):
        root = 'MiaCode_9.3_win_x64/'
        launcher = self.touch(root+'MiaCode.exe')
        app = self.touch(root+'app/MiaCode.exe')
        self.touch(root+'assets/skin/skinDX/tap.png')
        self.touch(root+'assets/SFX/answer.wav')
        ff = self.touch(root+'app/ffmpeg/ffmpeg.exe')
        for selection in (launcher, app, launcher.parent, self.home):
            info = inspect(self.home, selection)
            self.assertEqual(info['mia']['exe'], str(app))
            self.assertTrue(info['mia']['sfx'])
            self.assertEqual(info['ffmpeg'], str(ff))
            self.assertFalse(info['ffprobe'])
            self.assertIn('desktop_server.py',info['missing'])

    def test_latest_complete_package_and_explicit_choice(self):
        for ver in ('3.9', '3.10', '4.0'):
            self.touch(f'MiaCode-{ver}/bin/MiaCode.exe')
            if ver != '4.0':
                self.touch(f'MiaCode-{ver}/resources/assets/skins/custom/tap.png')
        self.assertIn('3.10',locate_mia(home=self.home)['exe'])
        old = self.home/'MiaCode-3.9/bin/MiaCode.exe'
        self.assertEqual(locate_mia(home=self.home, legacy=old)['exe'], str(old))
        os.environ['NDUA_MIACODE'] = str(old)
        self.assertFalse(locate_mia(home=self.home)['sfx'])
        self.assertNotIn('skin', locate_mia(self.home/'MiaCode-4.0'))
        self.assertFalse(locate_mia(self.home/'not-found.exe'))

    def test_no_cross_install_assets(self):
        self.touch('MiaCode-A/app/MiaCode.exe')
        self.touch('MiaCode-B/assets/skin/skinDX/tap.png')
        self.assertNotIn('skin', locate_mia(home=self.home))

    def test_flat_unicode_and_separate_media(self):
        exe = self.touch('工具 目录/MiaCode.exe')
        self.touch('工具 目录/assets/skin/skinSD/tap.png')
        self.touch('ffmpeg/bin/ffmpeg.exe')
        ff = self.touch('other/bin/ffmpeg.exe')
        probe = self.touch('other/bin/ffprobe.exe')
        mia = locate_mia(exe)
        self.assertEqual(mia['exe'], str(exe))
        self.assertTrue(mia['skin'].endswith('skinSD'))
        self.assertEqual(media_tools(self.home,mia,self.home/'other'),
                         {'ffmpeg': str(ff), 'ffprobe': str(probe)})
