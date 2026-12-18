import importlib
import json
import os
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import llm

HERE = Path(__file__).resolve().parent
chaining = importlib.import_module("1_prompt_chaining")
routing = importlib.import_module("2_routing")
parallel = importlib.import_module("3_parallelization")
orchestrator = importlib.import_module("4_orchestrator_workers")
evaluator = importlib.import_module("5_evaluator_optimizer")

SAMPLES = {
    "chaining": [
        {"name": "Smart bottle note", "text": (
            "pm notes - DO NOT SHARE. new thing launching q1 is called AquaPulse Smart Bottle.\n"
            "for gym ppl / students who forget to drink water. 750ml steel, keeps cold 24h.\n"
            "LED ring on cap glows every hour as reminder. app syncs over bluetooth & tracks\n"
            "daily intake. battery ~30 days on usb-c. dishwasher safe (w/o cap). rs 1,999.\n"
            "competitor is ~2.5k so we're cheaper. maybe launch on amazon first??")},
        {"name": "Junk note (stops at gate 1)", "text": "reminder: buy milk and call the plumber tomorrow"},
    ],
    "routing": [
        {"name": "Billing", "text": "Hi, I was charged Rs 299 twice this month on my Pro plan. Can I get one back?"},
        {"name": "Technical", "text": (
            "Since yesterday's update the Windows app crashes with error 0xC0000005 whenever I open "
            "a note that has an image in it. Sync on my phone still works.")},
        {"name": "Account", "text": "I lost my phone and now I can't get past the 2FA screen. How do I log in?"},
        {"name": "Feature request", "text": "Would love a dark mode for the web version! Great app otherwise."},
        {"name": "Angry (goes to a human)", "text": (
            "THIS IS THE THIRD TIME I'M WRITING. Your app deleted all my notes and nobody is "
            "answering. Fix it NOW or I'm leaving.")},
    ],
    "orchestrator": [
        {"name": "College tech fest", "text": "Plan a one-day college tech fest for 300 students with a Rs 50,000 budget."},
        {"name": "Study plan", "text": "Create a 2-week study plan to prepare for the Agentic AI exam while also finishing two assignments."},
    ],
    "evaluator": [
        {"name": "Extension email", "text": (
            "Write an email to my professor asking for a 3-day extension on the AI assignment "
            "because I had a fever and could not work. I can submit it by Friday 19 December.")},
        {"name": "Leave request", "text": (
            "Write an email to my hostel warden asking for permission to leave campus on Saturday "
            "for my cousin's wedding. I will be back by Sunday 8 pm.")},
    ],
    "parallel": [
        {"name": "Buggy order lookup", "text": parallel.CODE_UNDER_REVIEW.strip()},
        {"name": "Safe code", "text": (
            "def add(a: int, b: int) -> int:\n    return a + b")},
    ],
}


def run_chaining(data: dict) -> dict:
    try:
        result = chaining.run_chain(data["input"])
        return {"outcome": "completed", "english": result["english"]}
    except chaining.ChainStopped as reason:
        llm.step("CHAIN STOPPED by a gate", str(reason))
        return {"outcome": "stopped by a gate"}


def run_routing(data: dict) -> dict:
    result = routing.route_ticket(data["input"])
    return {"outcome": f"routed to {result['route']}"}


def run_parallel(data: dict) -> dict:
    if data.get("mode") == "voting":
        decision = parallel.voting(data["input"])
        return {"outcome": f"vote result: {decision}"}
    parallel.sectioning(data["input"])
    return {"outcome": "review merged"}


def run_orchestrator(data: dict) -> dict:
    result = orchestrator.run_orchestrator(data["input"])
    return {"outcome": f"{result['subtasks']} workers finished and the plan was combined"}


def run_evaluator(data: dict) -> dict:
    result = evaluator.run_loop(data["input"])
    if result["passed"]:
        return {"outcome": f"accepted after {result['rounds']} round(s)"}
    return {"outcome": f"best draft after {result['rounds']} rounds, not all criteria met"}


RUNNERS = {"chaining": run_chaining, "routing": run_routing, "parallel": run_parallel,
           "orchestrator": run_orchestrator, "evaluator": run_evaluator}


class Server(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args) -> None:
        pass

    def send_text(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            page = (HERE / "web" / "index.html").read_bytes()
            self.send_text(200, page, "text/html; charset=utf-8")
        elif self.path == "/api/info":
            info = {"provider": llm.PROVIDER, "model": llm.MODEL, "samples": SAMPLES}
            self.send_text(200, json.dumps(info).encode("utf-8"), "application/json")
        else:
            self.send_text(404, b"not found", "text/plain")

    def do_POST(self) -> None:
        if self.path != "/api/run":
            self.send_text(404, b"not found", "text/plain")
            return
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length) or b"{}")
        runner = RUNNERS.get(data.get("workflow"))
        text = (data.get("input") or "").strip()
        if runner is None or not text:
            self.send_text(400, b"workflow and input are required", "text/plain")
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        def send(event: dict) -> None:
            try:
                self.wfile.write((json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        before = dict(llm.STATS)
        llm.set_sink(send)
        data["input"] = text
        result: dict = {}
        try:
            result = runner(data)
        except Exception as error:
            send({"type": "error", "label": "ERROR", "content": str(error)})
        finally:
            llm.set_sink(None)
        stats = {key: llm.STATS[key] - before[key] for key in before}
        send({"type": "done", "stats": stats, "result": result})


def main() -> None:
    start = int(os.environ.get("PORT", "5055"))
    server = None
    for port in range(start, start + 20):
        try:
            server = Server(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit(f"No free port found between {start} and {start + 19}.")
    url = f"http://localhost:{port}"
    print(f"Agentic workflows app running at {url}  (provider={llm.PROVIDER}, model={llm.MODEL})")
    print("Press Ctrl+C to stop.")
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
