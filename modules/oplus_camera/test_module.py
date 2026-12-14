"""Offline checks against a locally built camera module, with no ADB access."""

import hashlib
import io
import subprocess
import unittest
import xml.etree.ElementTree as ET
import zipfile

from modules.oplus_camera import build


@unittest.skipUnless(build.OUTPUT.is_file(), "Build the camera ZIP first")
class CameraModuleTests(unittest.TestCase):
    def setUp(self):
        self.archive = zipfile.ZipFile(build.OUTPUT)
        self.addCleanup(self.archive.close)

    def test_scope_and_integrity(self):
        z = self.archive
        payload = {}
        for line in z.read("payload.sha256").decode().splitlines():
            digest, path = line.split("  ")
            self.assertEqual(hashlib.sha256(z.read(path)).hexdigest(), digest)
            payload[path] = digest
        self.assertCountEqual(
            z.namelist(),
            [*payload, "action.sh", "customize.sh", "module.prop", "payload.sha256"],
        )
        app = build.APP
        apk = f"{app}/OplusCamera.apk"
        xml = "system/product/etc/permissions/a52sxq-oplus-camera.xml"
        jar = f"system/product/framework/{build.SDK}.jar"
        self.assertEqual(payload[apk], build.APK_SHA)
        self.assertEqual(payload[jar], build.SDK_SHA)
        with zipfile.ZipFile(io.BytesIO(z.read(apk))) as source:
            libs = {
                name.split("/")[-1]: hashlib.sha256(source.read(name)).hexdigest()
                for name in source.namelist()
                if name.startswith("lib/arm64-v8a/") and name.endswith(".so")
            }
        self.assertEqual(len(libs), 36)
        libs.update(build.CLIENTS)
        for name, digest in libs.items():
            self.assertEqual(payload[f"{app}/lib/arm64/{name}"], digest)
        self.assertEqual(len(payload), 3 + len(libs))
        entries = ET.fromstring(z.read(xml)).findall("library")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].get("name"), build.SDK)
        self.assertEqual("system" + entries[0].get("file"), jar)
        with zipfile.ZipFile(io.BytesIO(z.read(jar))) as sdk:
            dex = sdk.read("classes.dex")
            for descriptor in (
                b"appinterface/adapter/CameraAdapterUtils",
                b"producer/device/Camera2Impl",
                b"consumer/apsAdapter/algorithm/NoneApsImpl",
            ):
                self.assertIn(b"Lcom/oplus/ocs/camera/" + descriptor + b";", dex)

    def test_scripts_match_source(self):
        for name in ("customize.sh", "action.sh"):
            data = self.archive.read(name)
            self.assertEqual(data, (build.HERE / name).read_bytes())
            self.assertTrue(self.archive.getinfo(name).external_attr >> 16 & 0o111)
            subprocess.run(["sh", "-n"], input=data, check=True)


if __name__ == "__main__":
    unittest.main()
