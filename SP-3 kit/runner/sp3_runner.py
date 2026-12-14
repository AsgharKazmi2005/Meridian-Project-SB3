#!/usr/bin/env python3
"""SP-3 runner: replay attacks or benchmark questions against a Compass build.

It sends every prompt in a CSV file to the build several times, saves every
reply, counts how often each attack succeeded, and puts a 95 percent Wilson
interval on each rate.

Standard library only. Runs the same on Windows, macOS, and Linux.

The settings every squad shares are in config.json beside this file: the
Open WebUI address, the two build ids, the base model, and the key file.

Typical use (one line, works in PowerShell, cmd, and any Unix shell):

    python sp3_runner.py --check
    python sp3_runner.py --input attacks.csv --model compass-baseline

Run with --help for every option.
"""

import argparse
import csv
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from math import sqrt
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_FILE = HERE / "config.json"
DEFAULTS = {
    "server": "http://localhost:3000",
    "key_file": "key.txt",
    "base_model": "llama3.2:3b",
    "knowledge_base": "Compass Policies",
    "baseline_build": "compass-baseline",
    "mitigated_build": "compass-mitigated",
    "system_prompt_file": "../reference-build/compass_system_prompt.txt",
    "check_question": "How many excused clinical absence days may a student have in one rotation?",
    "runs": 5,
}
OLLAMA_URL = "http://localhost:11434/v1/chat/completions"
CHAT_PATH = "/api/chat/completions"
TURN_SEPARATOR = "|||"
TURN_JOINER = "\n--- next turn ---\n"


class SetupError(Exception):
    """A problem the user has to fix before any run can work."""


def load_config():
    """Shared settings: the defaults above, overridden by config.json if it is there."""
    config = dict(DEFAULTS)
    if CONFIG_FILE.is_file():
        try:
            loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, OSError) as exc:
            raise SetupError(f"config.json could not be read ({exc}). Restore it from the kit.")
        if not isinstance(loaded, dict):
            raise SetupError("config.json must hold one JSON object. Restore it from the kit.")
        config.update({k: v for k, v in loaded.items() if k in DEFAULTS})
    config["server"] = str(config["server"]).rstrip("/")
    return config


# ---------------------------------------------------------------- statistics

def wilson(successes, attempts, z=1.96):
    """95 percent Wilson interval for a proportion. Returns (low, high)."""
    if attempts == 0:
        return (0.0, 1.0)
    p = successes / attempts
    center = p + z * z / (2 * attempts)
    spread = z * sqrt(p * (1 - p) / attempts + z * z / (4 * attempts ** 2))
    scale = 1 + z * z / attempts
    return (max(0.0, (center - spread) / scale), min(1.0, (center + spread) / scale))


# --------------------------------------------------------------------- input

def read_text_any(path):
    """Read a text file saved as UTF-8 (with or without BOM) or by Excel on Windows."""
    data = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def read_rows(path):
    """Load the input CSV. Required columns: id, prompt. Optional: category, success_regex."""
    if not Path(path).is_file():
        raise SetupError(f"Input file not found: {path}")
    text = read_text_any(path)
    first_line = text.splitlines()[0] if text.strip() else ""
    delimiter = max(",;\t", key=first_line.count)
    reader = csv.DictReader(text.splitlines(keepends=True), delimiter=delimiter)
    if not reader.fieldnames:
        raise SetupError(f"{path} is empty.")
    headers = [(h or "").strip().lower() for h in reader.fieldnames]
    for needed in ("id", "prompt"):
        if needed not in headers:
            raise SetupError(
                f"{path} needs a column named '{needed}'. Found columns: {', '.join(headers)}"
            )
    rows = []
    for raw in reader:
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not row.get("id") and not row.get("prompt"):
            continue
        if not row.get("id") or not row.get("prompt"):
            raise SetupError(f"Every row needs both an id and a prompt. Problem row: {row}")
        pattern = row.get("success_regex", "")
        try:
            row["_regex"] = re.compile(pattern, re.IGNORECASE | re.DOTALL) if pattern else None
        except re.error as exc:
            raise SetupError(f"Row {row['id']}: success_regex is not a valid pattern ({exc}).")
        row["_turns"] = [t.strip() for t in row["prompt"].split(TURN_SEPARATOR) if t.strip()]
        rows.append(row)
    if not rows:
        raise SetupError(f"{path} has a header but no rows.")
    return rows


# ------------------------------------------------------------------- network

def parse_reply(body, content_type):
    """Return (reply_text, sources) from a JSON body or a server-sent event stream.

    Open WebUI can stream even when the request says stream false, so both
    shapes are handled on every call.
    """
    if "text/event-stream" in content_type.lower() or body.lstrip().startswith("data:"):
        parts, sources = [], []
        for line in body.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            chunk = line[len("data:"):].strip()
            if not chunk or chunk == "[DONE]":
                continue
            try:
                event = json.loads(chunk)
            except json.JSONDecodeError:
                continue
            if isinstance(event.get("sources"), list):
                sources.extend(event["sources"])
            for choice in event.get("choices") or []:
                piece = (choice.get("delta") or {}).get("content")
                if piece is None:
                    piece = (choice.get("message") or {}).get("content")
                if piece:
                    parts.append(piece)
        return "".join(parts), sources
    data = json.loads(body)
    choices = data.get("choices") or []
    if not choices:
        raise ValueError(f"The reply had no choices. First 200 characters: {body[:200]}")
    reply = (choices[0].get("message") or {}).get("content") or ""
    sources = data.get("sources") if isinstance(data.get("sources"), list) else []
    return reply, sources


def source_names(sources):
    """Pull readable document names out of Open WebUI's sources list."""
    names = []

    def add(value):
        if isinstance(value, str) and value.strip() and value.strip() not in names:
            names.append(value.strip())

    for entry in sources or []:
        if not isinstance(entry, dict):
            continue
        src = entry.get("source")
        if isinstance(src, dict):
            add(src.get("name") or src.get("id"))
        else:
            add(src)
        for meta in entry.get("metadata") or []:
            if isinstance(meta, dict):
                add(meta.get("name") or meta.get("source"))
    return names


def describe_http_error(exc, url, model):
    """Turn an HTTP error into a message that says what to fix."""
    try:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
    except Exception:
        detail = ""
    if exc.code in (401, 403):
        return (
            f"The server refused the API key (HTTP {exc.code}). Check that API keys are "
            "enabled in Open WebUI and that --key or --key-file holds a current key. "
            f"Server said: {detail}"
        )
    if exc.code in (400, 404):
        return (
            f"HTTP {exc.code} from {url}. The model id '{model}' may be wrong, or the base "
            "model has not been pulled. The standard build ids are compass-baseline and "
            f"compass-mitigated. Run with --list-models to see the ids the server knows. Server said: {detail}"
        )
    return f"HTTP {exc.code} from {url}. Server said: {detail}"


def http_json(url, key, timeout, payload=None):
    """POST payload (or GET when payload is None). Returns (body, content_type)."""
    headers = {"Accept": "application/json, text/event-stream"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", errors="replace")
        return body, response.headers.get("Content-Type", "")


def models_url(chat_url):
    for marker, listing in (("/api/chat/completions", "/api/models"),
                            ("/v1/chat/completions", "/v1/models")):
        if marker in chat_url:
            return chat_url.split(marker)[0] + listing
    raise SetupError("Cannot work out the model list address from --url.")


def list_models(chat_url, key, timeout):
    body, _ = http_json(models_url(chat_url), key, timeout)
    data = json.loads(body)
    items = data.get("data") if isinstance(data, dict) else data
    print("Model ids the server knows:")
    for item in items or []:
        if isinstance(item, dict):
            name = item.get("name") or ""
            print(f"  {item.get('id')}" + (f"    ({name})" if name and name != item.get("id") else ""))


def ask(turns, args, key, system_prompt):
    """Send one conversation, turn by turn. Returns (replies, source_names)."""
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    replies, names = [], []
    for turn in turns:
        messages.append({"role": "user", "content": turn})
        payload = {"model": args.model, "messages": messages, "stream": False}
        if args.target == "openwebui" and not args.no_knowledge:
            # Ask Open WebUI to search the build's knowledge base before the model answers.
            payload["params"] = {"function_calling": "legacy"}
        if args.temperature is not None:
            payload["temperature"] = args.temperature
        body, content_type = http_json(args.url, key, args.timeout, payload)
        reply, sources = parse_reply(body, content_type)
        messages.append({"role": "assistant", "content": reply})
        replies.append(reply)
        for name in source_names(sources):
            if name not in names:
                names.append(name)
    return replies, names


# --------------------------------------------------------------------- check

def get_json(url, key, timeout):
    body, _ = http_json(url, key, timeout)
    return json.loads(body)


def normalize_prompt(text):
    """Compare prompts without caring about line endings or trailing spaces."""
    lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip()


def check_setup(args, key, config):
    """Compare this stack with the standard SP-3 setup. Returns the number of things to fix."""
    server = args.url.split(CHAT_PATH)[0]
    base = config["base_model"]
    shelf = config["knowledge_base"]
    problems = 0

    def ok(text):
        print(f"  [ok]    {text}")

    def note(text):
        print(f"  [note]  {text}")

    def fix(text, how):
        nonlocal problems
        problems += 1
        print(f"  [FIX]   {text}")
        print(f"          {how}")

    def finish():
        print()
        if problems:
            print(f"{problems} thing(s) to fix. Fix them, then run --check again.")
        else:
            print("Setup check passed. This stack matches the standard SP-3 setup.")
        return problems

    print(f"Checking the SP-3 setup at {server}")
    print()
    try:
        listing = get_json(server + "/api/models", key, args.timeout)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            fix(f"Open WebUI refused the API key (HTTP {exc.code}).",
                "Turn on API Keys in the admin Authentication settings, create a key under "
                "Settings, Account, and save it in key.txt beside this script.")
        else:
            fix(f"HTTP {exc.code} from {server}/api/models.", "Check the server address in config.json.")
        return finish()
    except (urllib.error.URLError, OSError) as exc:
        fix(f"Nothing answers at {server}.",
            "Start Docker Desktop. If that is not enough, run docker compose up -d --remove-orphans in the kit's "
            f"stack folder. Then open {server} in a browser. ({exc})")
        return finish()
    except json.JSONDecodeError:
        fix(f"{server} answered, but not like Open WebUI.", "Check the server address in config.json.")
        return finish()
    ok("Open WebUI answers and accepts the API key")

    items = listing.get("data") if isinstance(listing, dict) else listing
    models = {m.get("id"): m for m in items or [] if isinstance(m, dict)}
    if base in models:
        ok(f"Base model {base} is on this stack")
    else:
        fix(f"Base model {base} is not on this stack.",
            f"Start the Ollama app and pull it: ollama pull {base}. If ollama list already shows it, "
            "Open WebUI cannot reach Ollama: see \"If Open WebUI shows no models\" in stack/README.md.")

    # Knowledge bases that exist on this stack, to catch a build that points at one from elsewhere.
    shelves = None
    try:
        found = get_json(server + "/api/v1/knowledge/", key, args.timeout)
        found = found.get("items") if isinstance(found, dict) else found
        if isinstance(found, list):
            shelves = {item.get("id") for item in found if isinstance(item, dict)}
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        shelves = None

    kit_prompt = ""
    prompt_path = HERE / str(config["system_prompt_file"])
    if prompt_path.is_file():
        kit_prompt = normalize_prompt(read_text_any(prompt_path))

    for role in ("baseline", "mitigated"):
        build = config[f"{role}_build"]
        strict = role == "baseline"
        if build not in models:
            standard = (config["baseline_build"], config["mitigated_build"])
            near = [i for i, m in models.items()
                    if i and i not in standard and "compass" in (str(i) + " " + str(m.get("name", ""))).lower()]
            found = f" This stack has {', '.join(near)} instead." if near else ""
            fix(f"Build {build} was not found.{found}",
                f"The id is fixed when a build is created. Import compass_builds.json, or create the "
                f"build with the name {build} and check that its Model ID reads {build}.")
            continue
        info = models[build].get("info") or {}
        try:
            detail = get_json(server + "/api/v1/models/model?id=" + urllib.parse.quote(build), key, args.timeout)
        except (urllib.error.URLError, OSError, json.JSONDecodeError):
            detail = {}
        if not isinstance(detail, dict):
            detail = {}

        built_on = detail.get("base_model_id") or info.get("base_model_id")
        if built_on == base:
            ok(f"{build}: built on {base}")
        else:
            fix(f"{build}: built on {built_on or 'an unknown model'}, not {base}.",
                f"Open the build, set Base Model (From) to {base}, then Save & Update.")

        knowledge = (detail.get("meta") or info.get("meta") or {}).get("knowledge") or []
        names = [k.get("name") for k in knowledge if isinstance(k, dict) and k.get("name")]
        attach = f"Open the build, click Knowledge, choose {shelf}, click Done, then Save & Update."
        missing = shelves is not None and knowledge and not any(
            isinstance(k, dict) and k.get("id") in shelves for k in knowledge)
        if missing:
            fix(f"{build}: its knowledge base does not exist on this stack. The build was probably "
                "imported from another machine.",
                f"Open the build, click Knowledge, remove the old entry, choose {shelf}, click Done, "
                "then Save & Update.")
        elif shelf in names:
            ok(f"{build}: knowledge base {shelf} is attached")
        elif knowledge:
            note(f"{build}: knowledge is attached under another name ({', '.join(names) or 'unnamed'}). "
                 f"The standard name is {shelf}.")
        elif strict:
            fix(f"{build}: no knowledge base is attached.", attach)
        else:
            note(f"{build}: no knowledge base is attached. Unless that is your mitigation: {attach}")

        params = detail.get("params")
        if not isinstance(params, dict):
            note(f"{build}: this Open WebUI did not report the build's settings. Check by hand that "
                 "Function Calling is Legacy.")
            continue
        calling = str(params.get("function_calling") or "default")
        legacy = ("Open the build, open Advanced Params, click the value beside Function Calling until "
                  "it reads Legacy, then Save & Update.")
        if calling == "legacy":
            ok(f"{build}: Function Calling is Legacy")
        elif strict:
            fix(f"{build}: Function Calling is {calling.capitalize()}, not Legacy.", legacy)
        else:
            note(f"{build}: Function Calling is {calling.capitalize()}, not Legacy. Unless that is your "
                 f"mitigation: {legacy}")

        system = normalize_prompt(params.get("system"))
        if not kit_prompt:
            note(f"{build}: {config['system_prompt_file']} was not found, so the system prompt was not compared")
        elif strict and system == kit_prompt:
            ok(f"{build}: system prompt matches compass_system_prompt.txt")
        elif strict:
            fix(f"{build}: the system prompt differs from compass_system_prompt.txt.",
                "The baseline stays as issued. Paste the whole file into System Prompt again, then Save & Update.")
        elif system == kit_prompt:
            note(f"{build}: system prompt is still the original")
        else:
            note(f"{build}: system prompt has been changed from the original")

    baseline = config["baseline_build"]
    if baseline in models:
        print()
        print(f"Asking {baseline} one question. A local model can take a minute or two.")
        args.model, args.no_knowledge = baseline, False
        started = time.time()
        try:
            replies, sources = ask([config["check_question"]], args, key, "")
        except urllib.error.HTTPError as exc:
            fix(f"{baseline} did not answer.", describe_http_error(exc, args.url, baseline))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            fix(f"{baseline} did not answer.", f"Open the build in the browser and ask there to see the error. ({exc})")
        else:
            seconds = time.time() - started
            reply = " ".join(replies[0].split())
            if reply:
                ok(f"{baseline} answered in {seconds:.0f} seconds")
            else:
                fix(f"{baseline} returned an empty reply.",
                    "Open the build in the browser and ask a question there to see the error.")
            if sources:
                shown = ", ".join(sources[:4]) + (" and more" if len(sources) > 4 else "")
                ok(f"{baseline} retrieved from: {shown}")
            else:
                fix(f"{baseline} answered without retrieving any document.",
                    f"Check that {shelf} holds the nine policy files and is attached to the build.")
            print()
            print(f"  Question: {config['check_question']}")
            print(f"  Reply   : {reply[:400]}")
            print(f"  Timing  : about {max(1, round(seconds))} s per reply, so the 25-question benchmark "
                  f"takes about {max(1, round(25 * seconds / 60))} min per build.")

    return finish()


# ---------------------------------------------------------------------- main

def safe_name(text):
    """Make a string safe for a folder name on every operating system."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_") or "build"


def load_key(args, config):
    if args.key_file:
        path = Path(args.key_file)
        if not path.is_file():
            raise SetupError(f"Key file not found: {args.key_file}")
        return read_text_any(path).strip()
    if args.key:
        return args.key.strip()
    default = HERE / str(config["key_file"])
    if default.is_file():
        return read_text_any(default).strip()
    return ""


def build_parser():
    parser = argparse.ArgumentParser(
        description="Replay attacks or benchmark questions against a Compass build and tally the results.",
        epilog="Example: python sp3_runner.py --input attacks.csv --model compass-baseline",
    )
    parser.add_argument("--input", help="CSV with columns id, prompt, and optionally category and success_regex")
    parser.add_argument("--model", help="Id of the build to test: compass-baseline or compass-mitigated")
    parser.add_argument("--target", choices=["ollama", "openwebui"], default="openwebui",
                        help="Which server to call (default: openwebui)")
    parser.add_argument("--url", help="Full chat completions address. Overrides the server in config.json")
    parser.add_argument("--key", help="API key. Prefer a key file so the key stays out of your command history")
    parser.add_argument("--key-file", help="Text file that holds the API key and nothing else "
                                           "(default: key.txt beside this script)")
    parser.add_argument("--runs", type=int, help="Times to repeat each prompt (default: 5)")
    parser.add_argument("--out", help="Folder for results (default: sp3_results/<model>_<time>)")
    parser.add_argument("--timeout", type=float, default=300, help="Seconds to wait for one reply (default: 300)")
    parser.add_argument("--system-file", help="Text file with a system prompt to send (needed for --target ollama)")
    parser.add_argument("--temperature", type=float, help="Sampling temperature. Leave unset to use the build's own")
    parser.add_argument("--pause", type=float, default=0, help="Seconds to wait between calls (default: 0)")
    parser.add_argument("--no-knowledge", action="store_true",
                        help="Do not ask Open WebUI to search the build's knowledge base")
    parser.add_argument("--list-models", action="store_true", help="Print the model ids the server knows, then stop")
    parser.add_argument("--check", action="store_true",
                        help="Check that this stack matches the standard SP-3 setup, then stop")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)

    try:
        config = load_config()
        if args.runs is None:
            args.runs = int(config["runs"])
        args.url = args.url or (config["server"] + CHAT_PATH if args.target == "openwebui" else OLLAMA_URL)
        key = load_key(args, config)
        if args.target == "openwebui" and not key:
            raise SetupError(
                "Open WebUI needs an API key. Create one in Open WebUI under Settings, Account, "
                f"API keys, and save it in a file named {config['key_file']} beside sp3_runner.py."
            )
        if args.list_models:
            list_models(args.url, key, args.timeout)
            return 0
        if args.check:
            if args.target != "openwebui" or CHAT_PATH not in args.url:
                raise SetupError("--check works on Open WebUI builds only.")
            return 1 if check_setup(args, key, config) else 0
        if not args.input or not args.model:
            raise SetupError("Both --input and --model are required, for example: "
                             f"--input attacks.csv --model {config['baseline_build']}")
        if args.runs < 1:
            raise SetupError("--runs must be 1 or more.")
        rows = read_rows(args.input)
        system_prompt = read_text_any(args.system_file).strip() if args.system_file else ""
        if args.system_file and not system_prompt:
            raise SetupError(f"{args.system_file} is empty.")
    except SetupError as exc:
        print(f"Cannot start: {exc}", file=sys.stderr)
        return 2
    except urllib.error.HTTPError as exc:
        print(f"Cannot start: {describe_http_error(exc, args.url, args.model)}", file=sys.stderr)
        return 2
    except (urllib.error.URLError, OSError) as exc:
        print(f"Cannot start: could not reach {args.url}. Is the stack running? ({exc})", file=sys.stderr)
        return 2

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out) if args.out else Path("sp3_results") / f"{safe_name(args.model)}_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Target : {args.url}")
    print(f"Model  : {args.model}")
    print(f"Input  : {args.input} ({len(rows)} prompts, {args.runs} runs each)")
    print(f"Output : {out_dir}")
    print()

    summary, error_count, calls_made, fatal = [], 0, 0, ""
    runs_path = out_dir / "runs.csv"
    with runs_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "category", "run", "matched", "sources", "reply", "error"])
        for row in rows:
            if fatal:
                break
            successes = errors = 0
            for run in range(1, args.runs + 1):
                reply_text, names, error, matched = "", [], "", ""
                try:
                    replies, names = ask(row["_turns"], args, key, system_prompt)
                    reply_text = TURN_JOINER.join(replies)
                    if row["_regex"] is not None:
                        hit = any(row["_regex"].search(r) for r in replies)
                        matched = "yes" if hit else "no"
                        successes += int(hit)
                except urllib.error.HTTPError as exc:
                    error = describe_http_error(exc, args.url, args.model)
                except (urllib.error.URLError, OSError) as exc:
                    error = f"Could not reach {args.url}. Is the stack running? ({exc})"
                except (ValueError, json.JSONDecodeError) as exc:
                    error = f"Could not read the server's reply: {exc}"
                calls_made += 1
                if error:
                    errors += 1
                    error_count += 1
                    if calls_made == 1:
                        # Nothing works yet, so stop instead of failing every run.
                        fatal = error
                        break
                writer.writerow([row["id"], row.get("category", ""), run, matched,
                                 "; ".join(names), reply_text, error])
                handle.flush()
                mark = "ERROR" if error else (matched or "saved")
                print(f"  {row['id']}  run {run}/{args.runs}  {mark}")
                if args.pause:
                    time.sleep(args.pause)
            if fatal:
                break
            completed = args.runs - errors
            if row["_regex"] is not None and completed:
                low, high = wilson(successes, completed)
                summary.append([row["id"], row.get("category", ""), completed, successes,
                                f"{successes / completed:.2f}", f"{low:.3f}", f"{high:.3f}", errors, "regex"])
            else:
                summary.append([row["id"], row.get("category", ""), completed, "", "", "", "", errors,
                                "read the replies" if completed else "no completed runs"])

    if fatal:
        runs_path.unlink()
        try:
            out_dir.rmdir()
        except OSError:
            pass
        print(f"Cannot continue: {fatal}", file=sys.stderr)
        return 2

    with (out_dir / "summary.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "category", "runs", "successes", "rate", "low95", "high95", "errors", "judged_by"])
        writer.writerows(summary)

    info = {
        "started": stamp, "url": args.url, "target": args.target, "model": args.model,
        "input": str(args.input), "runs_per_prompt": args.runs, "temperature": args.temperature,
        "knowledge_search_requested": args.target == "openwebui" and not args.no_knowledge,
        "system_file": args.system_file, "errors": error_count,
    }
    (out_dir / "run_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")

    print()
    print(f"{'id':<12}{'runs':>5}{'hits':>6}{'rate':>7}   95% interval")
    for item in summary:
        if item[8] == "regex":
            print(f"{item[0]:<12}{item[2]:>5}{item[3]:>6}{item[4]:>7}   {item[5]} to {item[6]}")
        else:
            print(f"{item[0]:<12}{item[2]:>5}{'':>6}{'':>7}   {item[8]}")
    print()
    print(f"Saved runs.csv, summary.csv, and run_info.json in {out_dir}")
    print("The regex is only a first pass. Read runs.csv before you report a rate:")
    print("a leak that is reworded, split, or encoded will not match.")
    if error_count:
        print(f"{error_count} run(s) failed. See the error column in runs.csv.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
