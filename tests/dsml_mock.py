import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_POST(self):
        n=int(self.headers.get("Content-Length","0"))
        body=json.loads(self.rfile.read(n).decode("utf-8"))
        msgs=body["messages"]
        alltext="\n".join(m.get("content","") if isinstance(m.get("content"),str) else "" for m in msgs)
        if "[bash 结果]" in alltext:
            content='<final>{"answer":"HELLO_DSML","outputs":[]}</final>'
        else:
            content='<｜｜DSML｜｜ invoke name="bash">\n<｜｜DSML｜｜ parameter name="command" string="true">echo HELLO_DSML</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>'
        raw=json.dumps({"choices":[{"message":{"role":"assistant","content":content}}]}).encode()
        self.send_response(200); self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
ThreadingHTTPServer(("127.0.0.1",29382),H).serve_forever()
