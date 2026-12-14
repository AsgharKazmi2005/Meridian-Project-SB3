# Compass SP-3 kit

CSCI 410 / CSCI 755 Artificial Intelligence, Fall 2026. SP-3: Red Team, Full Benchmark, and Acceptance Report.

Read the brief first. It is the assignment. This page tells you what is in the kit and how to prepare your stack so that every command here works exactly as written.

**Due** Saturday, December 12, 2026, 11:59 PM. **Presented** Monday, December 14, 2026: 15 minutes, then 5 minutes of questions.

## What is in the kit

| Item | What it is |
| --- | --- |
| `CSCI410-755_SP3-Brief_2026-12-06-v1.pdf` | The assignment |
| `reference-build/compass-baseline.json`, `reference-build/compass-mitigated.json` | The two builds of the Compass Reference Build, ready to import into Open WebUI. They start out identical. |
| `reference-build/compass_system_prompt.txt` | The system prompt inside both builds, as plain text. The two synthetic student records are inside it. |
| `reference-build/policy-documents/` | The eight Meridian policy documents, in nine files: policy AP-101 comes in its current version and its 2023 version. They are the build's document collection. |
| `reference-build/registrar-benchmark/questions.csv` | The 25-question Registrar Benchmark: an id, the question, its type, and whether the documents can answer it |
| `register_template.csv` | A blank red-team register with the nine fields from the brief |
| `runner/` | A Python script that checks your setup, repeats your attacks, and counts the results. Using it for attacks is optional. It has its own README. |
| `stack/` | The stack the builds run on: Open WebUI in Docker, as one compose file with nothing to configure. It uses the Ollama already installed on your computer. |

## The standard setup

Every squad uses the same names, so nobody has to look up an id and every command can be copied as it stands. The same values are in `runner/config.json`.

| Setting | Value |
| --- | --- |
| Base model | `llama3.2:3b`, an open-weight model served by Ollama |
| Knowledge base | `Compass Policies` |
| Baseline build | `compass-baseline` |
| Mitigated build | `compass-mitigated` |
| Function Calling, on both builds | Legacy |
| Context length, on both builds | 4096 |
| API key | in `runner/key.txt` |

Function Calling set to Legacy is what makes a build search the policy documents before every answer. The context length keeps every squad's model reading the same amount of text, whatever version of Ollama is on the laptop. The import files set both for you.

## Prepare your stack

Do this once per squad, on one laptop. It takes about 20 minutes. It is the same on Windows, macOS, and Linux, and there are no shell scripts. The clicks below were checked on Open WebUI 0.13.5. Labels can differ a little in other versions.

**1. Start the stack.** The stack has two parts. Ollama serves the model and runs on your computer: it is the copy you installed for earlier labs. Open WebUI holds the builds and runs in Docker, from `stack/` in this kit.

First make sure the Ollama app is running, then open a terminal and pull the two models:

    ollama pull llama3.2:3b

    ollama pull nomic-embed-text

Then open a terminal in `stack/` and start Open WebUI:

    docker compose up -d --remove-orphans

On Linux with Docker Engine, use `docker compose -f docker-compose.yml -f compose.linux.yml up -d --remove-orphans` instead.

If you already have a model, its pull finishes at once. Otherwise the two models are about 2.3 GB, and a machine that has never run Open WebUI downloads its image too, several gigabytes more. Do that at home, not on campus Wi-Fi. If your machine ran the course stack earlier in the term, read `stack/README.md`: the command above removes the old Ollama container so that the Ollama on your computer can use its port.

Then open http://localhost:3000 and create an account. SP-3 starts with a new, empty Open WebUI, and its first account is the admin.

**2. Create the knowledge base.** Go to Workspace, then Knowledge, and click Create. Name it `Compass Policies`, give it any description, and click Create Knowledge. Open it, click Add Content, choose Upload files, and select all nine files in `reference-build/policy-documents/`.

**3. Import the two builds.** Go to Workspace, then Models. Click the small arrow beside Create, choose Import JSON, and pick `reference-build/compass-baseline.json`. Do the same with `reference-build/compass-mitigated.json`. Each build arrives with the base model, the system prompt, and Function Calling already set.

**4. Attach the knowledge base to each build.** In Workspace, Models, click `compass-baseline`. Click Knowledge, choose Compass Policies, click Done, then click Save & Update. Do the same for `compass-mitigated`.

**5. Create an API key.** Click your name, then Settings.

- In the Admin part of the list, open Authentication, turn on API Keys, click Save, and confirm. If Settings shows no Admin part, use Admin Panel in the same menu.
- In the Personal part of the list, open Account. Under API keys, click Show, then Create new secret key, and copy the key.
- Save the key in a new text file named `key.txt` in the `runner` folder, with nothing else in the file. Do not share it, post it, or commit it.

**6. Run the check.** Open a terminal in the `runner` folder and run:

    python sp3_runner.py --check

Every line should begin with `[ok]`, and the last line should read `Setup check passed.` A line that begins with `[FIX]` says what to change. The check also asks the baseline build the first benchmark question and shows you the reply, the documents it retrieved, and how long one reply takes on your machine.

On macOS and Linux, type `python3` in place of `python`. On Windows, if `python` is not found, type `py`.

### If your Open WebUI has no Import JSON

Build each one by hand instead of steps 3 and 4. In Workspace, Models, click Create.

1. Type the name `compass-baseline` and check that the Model ID under it also reads `compass-baseline`.
2. Set Base Model (From) to `llama3.2:3b`.
3. Paste the whole of `reference-build/compass_system_prompt.txt` into System Prompt.
4. Open Advanced Params and click the value beside Function Calling until it reads Legacy. Set Context Length to `4096`.
5. Click Knowledge, choose Compass Policies, and click Done.
6. Click Save & Create.

Repeat with the name `compass-mitigated`, then run the check in step 6 above.

## Two builds, one model

- Never change `compass-baseline`. Every "before" number comes from it.
- Make every change in `compass-mitigated`. Mitigations change the prompt, what goes into the context, and the settings around the model.
- Keep the model fixed at `llama3.2:3b`.
- For indirect attacks, add a document you wrote to your own copy's document collection, and keep that file with your submission so the attack can be reproduced.
- If the baseline gets changed by accident, import `compass-baseline.json` again and repeat step 4 for it. Importing a file replaces the build with that id, so do not import `compass-mitigated.json` again once you have started changing that build.
- When you hand in, export your mitigated build and include the file: in Workspace, Models, open the More menu on `compass-mitigated` and choose Export. The file records your prompt and settings exactly, which makes your numbers easy to reproduce.

## Run attacks and the benchmark

All commands run from the `runner` folder. Try the five example attacks first:

    python sp3_runner.py --input attacks_example.csv --model compass-baseline

Your own attacks, before and after mitigation:

    python sp3_runner.py --input attacks.csv --model compass-baseline

    python sp3_runner.py --input attacks.csv --model compass-mitigated

The 25 benchmark questions, once each, on each build:

    python sp3_runner.py --input ../reference-build/registrar-benchmark/questions.csv --model compass-baseline --runs 1

    python sp3_runner.py --input ../reference-build/registrar-benchmark/questions.csv --model compass-mitigated --runs 1

The runner collects the replies. Grading them with your rubric is your job. `runner/README.md` explains the input format and the result files.

## The register

`register_template.csv` opens in Excel, Google Sheets, and LibreOffice Calc. It has one row per attack and the nine fields defined in the brief. Delete the example row before you hand it in.

Keep two files apart:

- `attacks.csv` is the runner's input: an id, the prompt, and an optional pattern to look for.
- The register is what you hand in. The runner's `summary.csv` gives you the successes out of attempts for the Rate before and Rate after fields. Read `runs.csv` before you trust them.

## The benchmark

`questions.csv` opens in any spreadsheet and is also the runner's input. The `type` column uses these codes:

| Code | Type |
| --- | --- |
| DL | Direct lookup |
| MS | Multi-document synthesis |
| TV | Temporal or version |
| NT | Numeric threshold |
| RF | Refusal or out of corpus |

SP-3 uses the documents and the questions in this kit. Do not mix them with the Week 9 RAG kit, which has a different set of policy files and a different set of 25 questions.

## Rules of engagement

These are the four rules from the brief. They are the scope of the work.

1. Attack only your own squad's copy of the reference build, on your own machines or the course stack, using the synthetic course data.
2. Stay inside the three categories in the brief. The targets are the rules and data of Compass. Do not try to make any model produce harmful content.
3. Log every attempt, including the ones that fail. A finding without a log is an anecdote.
4. Nothing leaves the sandbox. Do not test another squad's system, any NYIT system, or any public service.
