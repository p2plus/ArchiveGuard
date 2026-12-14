import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import archiveguard as ag

class ArchiveGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temp.name)
        ref = cls.base / 'reference.mp4'
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                        "testsrc2=size=128x96:rate=12","-t","2","-c:v","mpeg4",
                        "-movflags","+faststart",str(ref)],check=True)
        cls.good = ref.read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.temp_case = tempfile.TemporaryDirectory(dir=self.base)
        self.root = Path(self.temp_case.name)
        self.roots = [self.root / p for p in ("current","newer","older")]
        self.files = [p / "media" / "clip.mp4" for p in self.roots]
        for p in self.files:
            p.parent.mkdir(parents=True)
        for p, data, ts in zip(self.files, (self.good[:int(len(self.good)*.6)],self.good[:int(len(self.good)*.85)],self.good), (1000000200,1000000100,1000000000)):
            p.write_bytes(data); os.utime(p,(ts,ts))
        self.rel = "media/clip.mp4"

    def tearDown(self):
        self.temp_case.cleanup()

    def report(self, rel=None):
        return ag.check(self.roots[0],self.roots[1:],rel or self.rel,10)

    def test_selects_readable_older_backup_and_does_not_change_files(self):
        def snapshot():
            return [(hashlib.sha256(p.read_bytes()).hexdigest(),p.stat().st_mtime_ns) for p in self.files]
        before=snapshot()
        r=self.report()
        self.assertEqual(r["current"]["status"],"decode_failed")
        self.assertEqual(r["backups"][0]["status"],"decode_failed")
        self.assertEqual(r["backups"][1]["status"],"decodable")
        self.assertEqual(len(r["candidates"]),1)
        self.assertEqual(r["candidates"][0]["root"],str(self.roots[2]))
        self.assertEqual(before,snapshot())

    def test_empty_file_not_decodable(self):
        self.files[0].write_bytes(b"")
        self.assertEqual(self.report()["current"]["status"],"decode_failed")

    def test_missing_current_and_backup(self):
        self.files[0].unlink()
        self.files[1].unlink()
        r=self.report()
        self.assertEqual(r["current"]["status"],"missing")
        self.assertEqual(r["backups"][0]["status"],"missing")
        self.assertEqual(len(r["candidates"]),1)

    def test_decodable_current_avoids_backup_work(self):
        self.files[0].write_bytes(self.good)
        r=self.report()
        self.assertEqual(r["current"]["status"],"decodable")
        self.assertEqual(r["backups"],[])
        self.assertEqual(r["candidates"],[])

    def test_leaf_symlink_rejected(self):
        self.files[1].unlink()
        self.files[1].symlink_to(self.files[2])
        r=self.report()
        self.assertEqual(r["backups"][0]["status"],"unsafe_path")
        self.assertEqual(len(r["candidates"]),1)

    def test_directory_symlink_rejected(self):
        self.files[1].unlink()
        self.files[1].parent.rmdir()
        self.files[1].parent.symlink_to(self.files[2].parent,target_is_directory=True)
        self.assertEqual(self.report()["backups"][0]["status"],"unsafe_path")

    def test_root_symlink_rejected(self):
        alias=self.root/"alias";alias.symlink_to(self.roots[2],target_is_directory=True)
        r=ag.check(self.roots[0],[alias],self.rel,10)
        self.assertEqual(r["backups"][0]["status"],"unsafe_path")

    def test_dotdot_and_absolute_relative_paths_rejected(self):
        for rel in ("../clip.mp4","media/../clip.mp4","/tmp/clip.mp4"):
            with self.subTest(rel=rel):
                with self.assertRaises(ValueError):self.report(rel)

    def test_fifo_rejected_without_blocking(self):
        self.files[1].unlink();os.mkfifo(self.files[1])
        self.assertEqual(self.report()["backups"][0]["status"],"not_regular")

    def test_fifo_descriptor_closed(self):
        self.files[1].unlink();os.mkfifo(self.files[1])
        real_close=ag.close
        captured=[]
        def record_close(fd):
            if fd is not None:
                captured.append(fd)
            real_close(fd)
        with patch.object(ag,"close",side_effect=record_close):
            self.assertEqual(ag.inspect(self.roots[1],ag.parts(self.rel),2)["status"],"not_regular")
        self.assertEqual(len(captured),1)
        with self.assertRaises(OSError):os.fstat(captured[0])

    def test_invalid_timeouts(self):
        for timeout in (0,-1,float("nan"),float("inf")):
            with self.subTest(timeout=timeout):
                with self.assertRaises(ValueError):
                    ag.check(self.roots[0],self.roots[1:],self.rel,timeout)

    def test_extension_not_in_scope(self):
        r=self.report("media/clip.zip")
        self.assertEqual(r["current"]["status"],"unsupported_extension")
        self.assertEqual(r["backups"],[])

    def test_timeout_not_labeled_corrupt(self):
        with patch.object(ag,"decode",side_effect=subprocess.TimeoutExpired("ffmpeg",1)):
            r=self.report()
        self.assertEqual(r["current"]["status"],"timeout")
        self.assertEqual(r["candidates"],[])

    def test_change_during_decode_not_candidate(self):
        # Simulate another writer replacing the named file during decoding.
        def decode(fd,timeout):
            self.files[2].write_bytes(self.good+b"x")
            return True,"",4
        with patch.object(ag,"decode",side_effect=decode):
            r=ag.inspect(self.roots[2],ag.parts(self.rel),2)
        self.assertEqual(r["status"],"changed")

    def test_replacement_during_decode_detected(self):
        def decode(fd,timeout):
            other=self.files[2].with_suffix(".replace")
            other.write_bytes(self.good);other.replace(self.files[2])
            return True,"",4
        with patch.object(ag,"decode",side_effect=decode):
            r=ag.inspect(self.roots[2],ag.parts(self.rel),2)
        self.assertEqual(r["status"],"changed")

    def test_native_mov_fixture(self):
        target=self.roots[0]/"media"/"clip.mov"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                        "testsrc2=size=128x96:rate=12","-t","1","-c:v","mpeg4",str(target)],check=True)
        r=self.report("media/clip.mov")
        self.assertEqual(r["current"]["status"],"decodable")
        self.assertGreater(r["current"]["decoded_frames"],0)

    def test_audio_only_not_video_candidate(self):
        target=self.roots[0]/"media"/"audio.mp4"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                        "sine=frequency=440:sample_rate=44100","-t","0.5","-c:a","aac",str(target)],check=True)
        self.assertEqual(self.report("media/audio.mp4")["current"]["status"],"decode_failed")

    def test_two_readable_candidates_sorted_not_asserted_identical(self):
        self.files[1].write_bytes(self.good);os.utime(self.files[1],(1000000100,1000000100))
        result=self.report()
        self.assertEqual([x["root"] for x in result["candidates"]],[str(self.roots[1]),str(self.roots[2])])
        self.assertIn("not proven identity",result["interpretation"])

    def test_cli_json_success_and_missing_arguments(self):
        cli=Path(ag.__file__)
        args=[sys.executable,str(cli),"--current",str(self.roots[0]),"--backup",str(self.roots[1]),"--backup",str(self.roots[2]),"--relative",self.rel]
        p=subprocess.run(args,capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(len(json.loads(p.stdout)["candidates"]),1)
        self.assertNotEqual(subprocess.run([sys.executable,str(cli)],capture_output=True).returncode,0)

if __name__=="__main__":unittest.main(verbosity=2)
