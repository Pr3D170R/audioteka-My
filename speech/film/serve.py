"""Serve rendered audio or video with HTTP byte ranges for seeking."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re


class PlayerHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        self.remaining = None
        media = {"/chapter.mp3": ("chapter.mp3", "audio/mpeg"),
                 "/video.mp4": ("video.mp4", "video/mp4")}
        entry = media.get(self.path.split("?")[0])
        if entry is None:
            return super().send_head()
        filename, content_type = entry
        path = Path(self.directory) / filename
        if not path.is_file():
            self.send_error(404)
            return None
        file = path.open("rb")
        size = os.fstat(file.fileno()).st_size
        start, end = 0, size - 1
        request = self.headers.get("Range")
        if request:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", request)
            if match and any(match.groups()):
                first, last = match.groups()
                if first:
                    start = int(first)
                    end = min(int(last), size - 1) if last else size - 1
                else:
                    start = max(0, size - int(last))
            if not match or not any(match.groups()) or start > end or start >= size:
                file.close()
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
        self.send_response(206 if request else 200)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if request:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        file.seek(start)
        self.remaining = end - start + 1
        return file

    def copyfile(self, source, outputfile):
        if self.remaining is None:
            return super().copyfile(source, outputfile)
        while self.remaining:
            chunk = source.read(min(self.remaining, 65536))
            if not chunk:
                break
            outputfile.write(chunk)
            self.remaining -= len(chunk)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--bind", default="127.0.0.1")
    args = parser.parse_args()
    if not (args.directory / "index.html").is_file():
        parser.error("Укажите папку результата с index.html")
    handler = partial(PlayerHandler, directory=str(args.directory.resolve()))
    print(f"Плеер: http://{args.bind}:{args.port}", flush=True)
    with ThreadingHTTPServer((args.bind, args.port), handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
