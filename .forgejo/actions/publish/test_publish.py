import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

import publish


class PublisherTests(unittest.TestCase):
    def test_partial_platforms_are_rejected_before_network(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'aria-x86_64-unknown-linux-musl.tar.gz'
            p.write_bytes(b'candidate')
            p.with_name(p.name+'.sha256').write_text(hashlib.sha256(p.read_bytes()).hexdigest())
            with patch.dict(os.environ,{'RELEASE_REPOSITORY':'aria','RELEASE_TAG':'v0.1.15','RELEASE_DIRECTORY':folder}),patch.object(publish.urllib.request,'build_opener') as opener:
                with self.assertRaisesRegex(RuntimeError,'platform'):publish.main()
                opener.assert_not_called()

    def test_publish_without_github_token(self):
        # 两个产品名都已改名，写请求必须打到解析出的新路径，旧路径的写请求会被跳转改成 GET。
        renamed = {'warp': 'yurun/warp-build', 'fiato': 'yurun/fan-control'}
        for repo in ('warp', 'fiato'):
            calls = []
            with tempfile.TemporaryDirectory() as folder:
                if repo == 'fiato':
                    p = Path(folder) / 'fanctl-x86_64-unknown-linux-musl.tar.gz'
                    p.write_bytes(b'candidate')
                    p.with_name(p.name + '.sha256').write_text(publish.digest(p))
                else:
                    for ext in ('.zip', '.deb', '.pkg.tar.zst'):
                        p = Path(folder) / ('WarpOss' + ext)
                        p.write_bytes(ext.encode())
                        p.with_name(p.name + '.sha256').write_text(publish.digest(p))
                assets = [{'name': f.name, 'digest': 'sha256:' + publish.digest(f)} for f in Path(folder).iterdir() if f.is_file()]
                class Opener:
                    def open(self, request, timeout=None):
                        calls.append((request.full_url, request.get_method(), request.data))
                        if request.get_method() == 'PATCH':
                            return io.BytesIO(b'{}')
                        if request.full_url == f'{publish.FORGEJO}/api/v1/repos/yurun/{repo}':
                            return io.BytesIO(json.dumps({'full_name': renamed[repo]}).encode())
                        return io.BytesIO(json.dumps([{'id': 1, 'tag_name': 'v0.1.2', 'assets': assets, 'draft': True}]).encode())
                env = {'RELEASE_REPOSITORY': repo, 'RELEASE_TAG': 'v0.1.2', 'RELEASE_DIRECTORY': folder, 'RELEASE_WRITE_TOKEN': 'test'}
                with patch.dict(os.environ, env, clear=True), patch.object(publish.urllib.request, 'build_opener', return_value=Opener()):
                    publish.main()
                self.assertFalse(any('.'.join(['api', 'github', 'com']) in url for url, _, _ in calls))
                patches = [(url, method, data) for url, method, data in calls if method == 'PATCH']
                self.assertEqual(len(patches), 1)
                self.assertEqual(patches[0][0], f'{publish.FORGEJO}/api/v1/repos/{renamed[repo]}/releases/1')
                self.assertFalse(any(f'/repos/yurun/{repo}/' in url for url, _, _ in calls))
                self.assertEqual(patches[0][2], b'{"draft":false}')


    def test_duplicate_artifact_names_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ["one", "two"]:
                (root/name).mkdir()
                (root/name/"WarpOss.zip").write_bytes(name.encode())
            with self.assertRaisesRegex(RuntimeError,"duplicate"):
                publish.verified_files("warp",root)


if __name__=='__main__':unittest.main()
