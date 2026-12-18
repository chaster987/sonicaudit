"""Exercise the packaged app outside the checkout, without a system Python on PATH."""

import json
import os
import subprocess
import sys
import tempfile
import urllib.request
import wave
from pathlib import Path


def check(exe: Path, version: str, folder: Path) -> None:
	env = {**os.environ, "PATH": "", "PYTHONPATH": "", "SONICAUDIT_DB": str(folder / "db")}
	options = {"cwd": folder, "env": env}
	track = folder / "测试 音乐.wav"
	with wave.open(str(track), "wb") as wav:
		wav.setparams((1, 2, 44100, 0, "NONE", "NONE"))
		wav.writeframes(bytes(88200))
	subprocess.run(
		[exe, "scan", folder, "--json", "report.json"], **options, check=True, timeout=60
	)
	report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
	assert report["audio_files_scanned"] == 1
	twin = folder / "Copy.wav"
	twin.write_bytes(track.read_bytes())
	for reused in (0, 2):
		subprocess.run(
			[exe, "scan", folder, "--duplicates", "exact", "--json", "result.json"],
			**options, check=True, timeout=60,
		)
		result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
		assert result["stats"]["reused"] == reused
		assert result["duplicates"][0]["kind"] == "exact"
	history = json.loads(subprocess.check_output([exe, "history"], **options, timeout=60))
	assert len(history) == 3 and history[0]["reused"] == 2
	with subprocess.Popen(
		[exe, "ui", "--port", "0", "--no-browser"], stdout=subprocess.PIPE, **options
	) as app:
		try:
			line = app.stdout.readline().decode("utf-8")
			assert "http://127.0.0.1:" in line, line
			base = line.split()[4]
			for route, expected in [
				("", b"sa-token"), ("styles.css", b".hero"), ("app.js", b"startScan"),
				("library.js", b"createLibraryView"), ("icon.svg", b"<svg"),
				("api/health", version.encode()),
			]:
				with urllib.request.urlopen(base + route, timeout=10) as response:
					assert expected in response.read(), route
		finally:
			if sys.platform == "win32":
				subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], check=False)
			else:
				app.terminate()


if __name__ == "__main__":
	with tempfile.TemporaryDirectory() as tmp:
		check(Path(sys.argv[1]).resolve(), sys.argv[2], Path(tmp))
