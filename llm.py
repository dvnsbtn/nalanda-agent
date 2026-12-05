"""
The agent loop, shared by both agents in this project.

The model gets a goal and a list of tools. Each turn it either calls tools
(we run them and send back the results) or answers in plain text, which
means it is finished.
"""
import json
import logging
import time
from pathlib import Path

from google import genai
from google.genai import errors, types

from config import MODEL

client = genai.Client()  # reads GEMINI_API_KEY from the environment
log = logging.getLogger("agent")

usage = {"input": 0, "output": 0, "calls": 0}


def text(s):
    return types.Part(text=s)


def upload_pdf(path: Path):
    """Uploads a PDF once so every turn can refer to it instead of resending the bytes."""
    f = client.files.upload(file=str(path), config={"mime_type": "application/pdf"})
    while f.state and f.state.name == "PROCESSING":
        time.sleep(2)
        f = client.files.get(name=f.name)
    return types.Part.from_uri(file_uri=f.uri, mime_type="application/pdf")


def user(*parts):
    return types.Content(role="user", parts=[text(p) if isinstance(p, str) else p for p in parts])


def _generate(contents, config, attempts=6):
    """One model call. Waits and retries when the free tier's rate limit is hit."""
    for attempt in range(attempts):
        try:
            response = client.models.generate_content(model=MODEL, contents=contents, config=config)
            break
        except errors.APIError as e:
            if e.code == 429 and "quota" in str(e).lower() and "per day" in str(e).lower():
                raise  # daily free-tier quota is used up; waiting won't help
            if e.code in (429, 500, 503) and attempt < attempts - 1:
                wait = 20 * (attempt + 1)
                log.warning("API returned %s, waiting %ds", e.code, wait)
                time.sleep(wait)
                continue
            raise

    meta = response.usage_metadata
    if meta:
        usage["input"] += meta.prompt_token_count or 0
        usage["output"] += (meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0)
    usage["calls"] += 1

    if not response.candidates or response.candidates[0].content is None:
        reason = response.prompt_feedback or (response.candidates and response.candidates[0].finish_reason)
        raise RuntimeError(f"The model returned no answer ({reason})")
    return response


def _check_input(schema, args):
    """Make sure the model's arguments match the tool's schema before running anything."""
    types_ = {"string": str, "integer": int}
    for name in schema.get("required", []):
        if name not in args:
            return f"missing argument '{name}'"
    for name, value in args.items():
        expected = schema["properties"].get(name, {}).get("type")
        if expected == "integer" and isinstance(value, float) and value.is_integer():
            args[name] = int(value)
        elif expected in types_ and not isinstance(value, types_[expected]):
            return f"argument '{name}' should be {expected}"
    return None


def run_agent(system, contents, tools, handlers, max_turns=30):
    """
    Runs the loop until the model stops calling tools, then returns its final text.
    `handlers` maps each tool name to the Python function that does the work.
    `contents` is updated in place, so the caller can continue the conversation later.
    """
    schemas = {t["name"]: t["parameters"] for t in tools}
    config = types.GenerateContentConfig(
        system_instruction=system,
        tools=[types.Tool(function_declarations=[
            types.FunctionDeclaration(
                name=t["name"],
                description=t["description"],
                parameters_json_schema=t["parameters"] if t["parameters"].get("properties") else None,
            )
            for t in tools
        ])],
        # We run the tools ourselves, so turn off the SDK's automatic calling.
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        max_output_tokens=65536,
    )

    for _ in range(max_turns):
        response = _generate(contents, config)
        contents.append(response.candidates[0].content)

        calls = response.function_calls or []
        if not calls:
            return response.text or ""

        parts = []
        for call in calls:
            args = dict(call.args or {})
            log.info("-> %s(%s)", call.name, _preview(args))
            if call.name not in handlers:
                result = {"error": f"unknown tool {call.name}"}
            elif (problem := _check_input(schemas[call.name], args)):
                result = {"error": problem}
            else:
                try:
                    result = {"result": handlers[call.name](**args)}
                except Exception as e:  # report the failure to the model so it can react
                    result = {"error": f"{type(e).__name__}: {e}"}
            log.info("<- %s", json.dumps(result, default=str)[:200])
            parts.append(types.Part.from_function_response(name=call.name, response=result, id=call.id))
        contents.append(types.Content(role="user", parts=parts))

    raise RuntimeError(f"Stopped after {max_turns} turns without finishing")


def ask_json(system, parts, schema):
    """One request whose answer must be JSON matching `schema`."""
    config = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_json_schema=schema,
        max_output_tokens=16384,
    )
    response = _generate([user(*parts)], config)
    return json.loads(response.text)


def _preview(args):
    short = {k: (v[:60] + "..." if isinstance(v, str) and len(v) > 60 else v) for k, v in args.items()}
    return ", ".join(f"{k}={v!r}" for k, v in short.items())
