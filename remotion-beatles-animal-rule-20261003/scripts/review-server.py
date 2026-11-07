from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import re,mimetypes,json
R=Path(__file__).resolve().parents[1]
FILES={'/output/review.html','/output/beatles-animal-rule.mp4','/output/cover.jpg','/output/beatles-animal-rule.mp4'}
class Handler(BaseHTTPRequestHandler):
 def do_HEAD(self):self.serve(False)
 def do_GET(self):self.serve(True)
 def serve(self,body):
  route=self.path.split('?')[0]
  if route=='/':route='/output/review.html'
  if route not in FILES:self.send_error(404);return
  p=R/route.lstrip('/')
  if not p.exists():self.send_error(404);return
  size=p.stat().st_size;start=0;end=size-1;value=self.headers.get('Range');match=re.fullmatch(r'bytes=(\d+)-(\d*)',value or '')
  if value and not match:self.send_error(416);return
  if match:
   start=int(match[1]);end=min(size-1,int(match[2])) if match[2] else size-1
   if start>end:self.send_error(416);return
  self.send_response(206 if match else 200);self.send_header('Content-Type',mimetypes.guess_type(p.name)[0] or 'application/octet-stream');self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes')
  if match:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
  self.end_headers()
  if body:
   try:
    with p.open('rb') as f:
     f.seek(start);left=end-start+1
     while left:
      b=f.read(min(1024*1024,left));self.wfile.write(b);left-=len(b)
   except (BrokenPipeError,ConnectionResetError):pass
 def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
url=f'http://localhost:{server.server_port}/output/review.html'
(R/'output/review-url.txt').write_text(url)
print(url,flush=True)
server.serve_forever()
