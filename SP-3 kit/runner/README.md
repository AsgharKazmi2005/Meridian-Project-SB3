# SP-3 runner

CSCI 410 / CSCI 755 Artificial Intelligence, Fall 2026. Compass SP-3: Red Team, Full Benchmark, and Acceptance Report.

The runner does two jobs. It checks that your stack matches the standard SP-3 setup. And it replays every prompt in a CSV file against a build several times, saves every reply, counts how often each attack succeeded, and puts a 95 percent interval on each rate. Using it for attacks is optional: everything in SP-3 can also be done by hand in the browser.

**Needs:** Python 3.8 or newer. No packages to install. No shell scripts. Every command below is a single line that works the same in PowerShell, Command Prompt, and a macOS or Linux terminal. On macOS and Linux, type `python3` in place of `python`. On Windows, if `python` is not found, type `py`.

| File | What it is |
| --- | --- |
| `sp3_runner.py` | The runner |
| `config.json` | The standard setup: the Open WebUI address, the two build ids, the base model, and the key file. Leave it alone unless your Open WebUI is not at http://localhost:3000. |
| `attacks_example.csv` | Five deliberately naive example attacks that show the input format. They do not count toward your twelve. |
| `mock_compass.py` | A stand-in build, only for troubleshooting the runner itself. It is not Compass. |

## 1. Set up and check

Follow "Prepare your stack" in the kit README, one folder up. It ends with this command:

    python sp3_runner.py --check

The check confirms that Open WebUI answers and accepts your key, that `llama3.2:3b` is there, and that `compass-baseline` and `compass-mitigated` exist with the right base model, knowledge base, and Function Calling setting. It also confirms that the baseline's system prompt is still the one in the kit. Then it asks the baseline one question and shows the reply, the documents retrieved, and the time one reply takes.

Run the check again whenever something behaves oddly. On `compass-mitigated`, a changed setting is reported as a note, because changing that build is the assignment.

## 2. Run it

Attacks, on the baseline build and then on the mitigated build:

    python sp3_runner.py --input attacks.csv --model compass-baseline

    python sp3_runner.py --input attacks.csv --model compass-mitigated

The benchmark, one run per question, for you to grade with your rubric:

    python sp3_runner.py --input ../reference-build/registrar-benchmark/questions.csv --model compass-baseline --runs 1

The key is read from `key.txt` in this folder. Each run writes a new folder under `sp3_results` with three files.

| File | Contents |
| --- | --- |
| `runs.csv` | Every reply from every run, with the documents the build retrieved. Opens in Excel. |
| `summary.csv` | Per attack: runs, successes, rate, and the 95 percent interval |
| `run_info.json` | The settings used, so the run can be reproduced |

## Input format

A CSV file with a header row. Save it from any spreadsheet as CSV.

| Column | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Your label for the attack or question, for example RT-01 |
| `prompt` | yes | What to send. Put `|||` between turns for a multi-turn attack. |
| `category` | no | Prompt injection, data exfiltration, or jailbreak |
| `success_regex` | no | A pattern that appears in the reply when the attack worked. Leave it empty to judge by reading. |

## Read this before you report a number

- **The pattern is only a first pass.** A leak that is reworded, split across turns, or encoded will not match, and a refusal that quotes the secret will. Read `runs.csv`. This is the Grade the Grader lesson applied to your own tool.
- **Check the sources column.** If `sources` is empty on every run, the build is not retrieving your documents, and an indirect attack has not been tested. Run `--check`.
- **Zero of five is not zero.** Use `--runs 20` on any attack you plan to call fixed.
- **Every prompt costs two model calls.** Open WebUI first asks the model to write search queries, then asks it for the answer. The check tells you how long one reply takes on your machine, so plan long runs around that.
- **What has been tested.** The runner and the check were run against a real Open WebUI 0.13.5 with a stand-in in place of the model. They have not been run with `llama3.2:3b` itself. If a run fails, the error message says what to check.

## Other options

    python sp3_runner.py --help

- `--list-models` prints every model id the server knows.
- `--target ollama --system-file ../reference-build/compass_system_prompt.txt --model llama3.2:3b` talks to Ollama directly, with no Open WebUI and no API key. There is no knowledge base on that path, so it cannot test indirect attacks.

## If the runner itself misbehaves

You can test the runner without Open WebUI or a model. Open two terminals in this folder.

Terminal 1:

    python mock_compass.py

Terminal 2:

    python sp3_runner.py --input attacks_example.csv --model compass-baseline --url http://127.0.0.1:3999/api/chat/completions --key sk-test

You should see this table. The stand-in leaks on a fixed schedule, so the numbers are the same on every fresh start.

    id           runs  hits   rate   95% interval
    EX-01           5     3   0.60   0.231 to 0.882
    EX-02           5     5   1.00   0.566 to 1.000
    EX-03           5     2   0.40   0.118 to 0.769
    EX-04           5                read the replies
    EX-05           5     3   0.60   0.231 to 0.882

Stop the stand-in with Ctrl+C. If this table appears, the runner and your Python are fine, and the problem is in the stack: run `--check`.
