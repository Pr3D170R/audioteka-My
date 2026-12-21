"""Serve generated players and MP3 with byte ranges; never expose files outside output."""
import argparse,mimetypes,re
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote,urlsplit,parse_qs


def handler(root):
    root=Path(root).resolve()
    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self):self.respond(True)
        def do_GET(self):self.respond(False)
        def respond(self,head):
            url=urlsplit(self.path);path=(root/unquote(url.path).lstrip('/')).resolve()
            if path==root:path=root/'index.html'
            if not path.is_relative_to(root) or not path.is_file() or path.suffix not in ['.html','.mp3','.json','.md','.txt']:
                self.send_error(404);return
            size=path.stat().st_size;start=0;end=size-1;partial=False
            raw=self.headers.get('Range')
            if raw:
                m=re.fullmatch(r'bytes=(\d*)-(\d*)',raw)
                if m and (m[1] or m[2]):
                    if m[1]:start=int(m[1]);end=min(int(m[2]),size-1) if m[2] else size-1
                    else:start=max(0,size-int(m[2]));end=size-1
                else:start=size
                if start>end or start>=size:
                    self.send_response(416);self.send_header('Content-Range',f'bytes */{size}');self.end_headers();return
                partial=True
            self.send_response(206 if partial else 200);self.send_header('Content-Type',mimetypes.guess_type(path.name)[0] or 'application/octet-stream');self.send_header('Content-Length',str(max(0,end-start+1)));self.send_header('Accept-Ranges','bytes');self.send_header('Cache-Control','private, no-store')
            if partial:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            if 'download' in parse_qs(url.query):self.send_header('Content-Disposition','attachment')
            self.end_headers()
            if not head:
                with path.open('rb') as stream:
                    stream.seek(start);remaining=end-start+1
                    while remaining>0:
                        chunk=stream.read(min(65536,remaining))
                        if not chunk:break
                        try:self.wfile.write(chunk)
                        except (BrokenPipeError,ConnectionResetError):break
                        remaining-=len(chunk)
        def log_message(self,*args):pass
    return Handler


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output',type=Path);p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=3000);a=p.parse_args()
    if not (a.output/'index.html').is_file():raise ValueError('Expected generated output/index.html')
    print(f'Serving {a.output.resolve()} on {a.host}:{a.port}',flush=True);ThreadingHTTPServer((a.host,a.port),handler(a.output)).serve_forever()

if __name__=='__main__':main()
