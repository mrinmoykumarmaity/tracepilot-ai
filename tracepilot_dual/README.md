# TracePilot | Ollama + Groq

This folder is a Python add-on for your existing local TracePilot project. It includes a complete environment template, an optional local setup command and a provider router. Your existing worker must call the router. The frontend, database, retrieval and incident analyser remain part of your original app.

## Windows quick start

Copy the folder named `tracepilot_dual` from the ZIP directly into the project root beside your existing .env. Use the project's Python 3.10+ virtual environment. Start Ollama for Windows. In PowerShell, from the project root run the following.

```powershell
python -m pip install -r .\tracepilot_dual\requirements.txt
ollama pull llama3.2
python -m tracepilot_dual setup
python -m unittest tracepilot_dual.test_router -v
python -m tracepilot_dual compare
```

Setup prompts for your Groq key locally. The key stays hidden while typing. Press Enter to keep an existing valid key. Keep the real .env out of Git. If it was already tracked, adding an ignore rule is insufficient. Remove the tracked copy from the Git index and rotate any exposed secrets.

Setup updates AI provider settings, the model names, endpoint and a 25-second timeout in the root development .env. It preserves other existing single-line settings. It creates a random JWT secret for a blank or original dummy JWT value. This can invalidate old sessions. It adds .env to .gitignore. If .env is missing, it starts from TracePilot_Env.txt. If you use a different file location, a Docker worker or a custom environment loader, review the template and the router's settings() function before integrating. Process environment values override .env.

The compare command makes real requests using only a fixed synthetic example with 200 attempts and 150 failures. It can use Groq quota. It does not load user files or query your database. Look for mode "compare" and two successful results. This confirms provider access and JSON parsing in this module. It does not test the application worker.

## Integration in the backend

Use the results of your existing deterministic classifier. Start with private mode for all cases. Only supply Source.BUILTIN_SAMPLE for a server-verified, immutable, bundled sample. Reject a request that mixes a sample ID and an upload. The request body, service name and file name must never confer permission to call Groq. For private invocations, even an explicit compare or groq selection routes locally.

```python
from tracepilot_dual import Facts, Source, analyse

# Example inside an async worker. Adapt these field names to your app.
async def explain_case(report, *, verified_builtin=False, seconds_left=30.0):
    facts = Facts(report.classification, report.attempts, report.failed)
    return await analyse(
        facts,
        source=Source.BUILTIN_SAMPLE if verified_builtin else Source.PRIVATE,
        mode="compare" if verified_builtin else "ollama",
        budget_seconds=max(0.0, seconds_left - 2.0),
    )
```

The default AI_PROVIDER remains ollama, compatible with the three values in the supplied template. The adapter implements compare and auto as per-call modes. Call analyse inside your existing worker after computing the classification, in place of duplicate model calls. Pass the remaining budget so there is time to commit the case. In a synchronous worker with no running event loop, use asyncio.run on the coroutine. Restart both API and worker after changing settings.

- ollama uses local Llama 3.2 over loopback.
- groq requests Groq only on trusted built-in samples.
- auto tries Groq for a trusted sample, then Ollama if the cloud request fails. All private cases go directly to Ollama.
- compare runs both concurrently for a trusted sample. If only one succeeds, its name appears as the effective mode. Each failed provider gets its own status. If neither provider succeeds, keep the rules-only report.

Only the class and two counts are passed to the models. Raw logs, user prompts and document text are excluded. Keep the existing evidence and runbook pipeline. A valid response has a matching classification and a short draft. The router checks structure and label, not factual entailment. Pass drafts to the application's evidence verifier before any publication. Suppress unverified drafts or use a deterministic template. Keep the original counts, citations and recommended actions in the authoritative report. Render external text as plain text. Never display hidden reasoning or provider keys.

## Diagnostics

- connection_error on Ollama usually means the local service cannot be reached. Check that Ollama is running and the worker uses the same Windows host.
- http_404 on Ollama can mean the local model is missing. Check ollama list.
- groq_disabled_or_key_missing means the worker has no enabled key. Check process overrides and the active .env location without printing credentials.
- http_401 from Groq suggests a credential issue. http_429 indicates a request limit. Check the Groq console.
- invalid_config_or_response means an endpoint or model setting failed validation, or the output did not match the expected JSON schema or classification. Keep the rules-only fallback.
- timeout on first startup can occur while loading a model. Warm it with ollama run llama3.2 "Hello" before retrying.

## Reference links

- [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)
- [Ollama for Windows](https://docs.ollama.com/windows)
- [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
- [Groq model catalogue](https://console.groq.com/docs/models)
