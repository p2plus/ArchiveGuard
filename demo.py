"""Generate temporary synthetic media and print a real ArchiveGuard report."""
from pathlib import Path
import tempfile
import json
import subprocess
import os
from archiveguard import check

def main():
    with tempfile.TemporaryDirectory(prefix="archiveguard-demo-") as directory:
        root=Path(directory)
        roots=[root/label for label in ("current","backup-new","backup-old")]
        relative="media/clip.mp4"
        files=[p/relative for p in roots]
        for p in files:p.parent.mkdir(parents=True)
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=128x96:rate=12",
                        "-t","2","-c:v","mpeg4","-movflags","+faststart",str(files[2])],check=True)
        original=files[2].read_bytes()
        files[0].write_bytes(original[:int(len(original)*.60)])
        files[1].write_bytes(original[:int(len(original)*.85)])
        for p,t in zip(files,(1000000200,1000000100,1000000000)):
            os.utime(p,(t,t))
        result=check(roots[0],roots[1:],relative,10)
        # Portable example report: replace the transient absolute fixture roots only.
        for item in [result["current"],*result["backups"],*result["candidates"]]:
            item["root"]=Path(item["root"]).name
        print(json.dumps(result,indent=2,ensure_ascii=False))
        assert result["current"]["status"]=="decode_failed"
        assert result["backups"][0]["status"]=="decode_failed"
        assert len(result["candidates"])==1 and result["candidates"][0]["root"]=="backup-old"

if __name__=="__main__":
    main()
