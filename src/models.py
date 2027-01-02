from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import anthropic
import openai

from ._shared.generation import Generation
from .club_safety import Budget, Halt

if TYPE_CHECKING:
    from .config import Config, ModelConfig

log = logging.getLogger(__name__)

# Which token-limit parameter each model accepts, learned on first call.
_TOKEN_PARAM: dict[tuple[str, str | None, str], str] = {}

# One client per provider, reused. Constructing a client per call leaks its
# connection pool: a 120-generation run at CONCURRENCY=4 was found holding 18
# ESTABLISHED sockets and climbing, then stalled at 0% CPU with no progress for
# 50 minutes.
_CLIENTS: dict[tuple[str, str | None, str], object] = {}

# An explicit, short timeout matters more than the number itself. Without one, a
# request that never returns holds its semaphore slot forever; with only four
# slots, four such requests deadlock the entire run — which is what happened.
# Failing fast and retrying is strictly better than hanging: a retry costs
# seconds, a hang costs the run.
REQUEST_TIMEOUT_S = 120.0
MAX_RETRIES = 3

# Discord's per-message limit is 2000 characters. This is the bot's default
# ceiling; channels.py chunks anything longer rather than dropping it.
MAX_RESPONSE_LEN = 1900


async def generate(
    config: Config,
    model: ModelConfig,
    system_prompt: str,
    user_message: str,
    max_tokens: int = 2048,
) -> str:
    """Text-only convenience wrapper. The bot consumes structured results."""
    return (await generate_detailed(
        config, model, system_prompt, user_message, max_tokens
    )).text


# SHARED: The one path for every model call. An error comes back as a labelled placeholder, not
# an exception. This copy refuses a call with no key or model id; the sibling project instead
# skips providers that failed its startup check.
async def generate_detailed(
    config: Config,
    model: ModelConfig,
    system_prompt: str,
    user_message: str,
    max_tokens: int = 2048,
    max_len: int | None = MAX_RESPONSE_LEN,
    *, budget: Budget | None = None,
) -> Generation:
    """Generate a response, routing to the correct SDK.

    max_len=None preserves full text for measurement and for chunked bot posts.
    For metered calls the bot reserves the first attempt. Any additional
    parameter negotiation below requires a separate reservation.
    """
    try:
        if not model.model_id or not config.api_key_for(model.provider):
            raise ValueError("Configure a model ID and provider key before generation.")
        if model.provider == "anthropic":
            text, reason, extra = await _call_anthropic(
                config, model, system_prompt, user_message, max_tokens, budget)
        else:
            text, reason, extra = await _call_openai_compat(
                config, model, system_prompt, user_message, max_tokens, budget)
    except Halt:
        raise
    except Exception as e:
        log.error("Error calling %s: %s", model.name, type(e).__name__)
        return Generation(
            f"*[{model.display_name} is having a moment and couldn't respond: {type(e).__name__}]*",
            "error", 0, False)

    raw = len(text)
    if max_len is not None and raw > max_len:
        return Generation(text[:max_len], reason, raw, True, **extra)
    return Generation(text, reason, raw, False, **extra)


# SHARED: Calls Claude and joins every text block. If there is no text, this copy marks it as an
# error; the sibling project returns it as a normal result.
async def _call_anthropic(
    config: Config,
    model: ModelConfig,
    system_prompt: str,
    user_message: str,
    max_tokens: int,
    budget: Budget | None = None,
) -> tuple[str, str, dict]:
    client_key = ("anthropic", None, config.api_key_for("anthropic"))
    if budget is not None:
        client_key += ("metered",)
    client = _CLIENTS.get(client_key)
    if client is None:
        client = _CLIENTS[client_key] = anthropic.AsyncAnthropic(
            api_key=config.api_key_for("anthropic"),
            timeout=REQUEST_TIMEOUT_S,
            max_retries=0 if budget else MAX_RETRIES,
        )
    response = await client.messages.create(
        model=model.model_id,
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )
    # stop_reason: "end_turn" when it finished, "max_tokens" when it was cut off.
    reason = {"end_turn": "stop", "stop_sequence": "stop", "max_tokens": "length"}.get(
        response.stop_reason, response.stop_reason or "unknown"
    )

    if budget is None and reason != "length":
        reason = "stop"  # preserve historical experiment normalization

    # Text need not be the first block. Historical debugging linked first-block
    # assumptions to pilot failures; the record audit alone cannot prove cause.
    text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")

    # Count returned blocks separately from visible text. An empty thinking
    # field does not establish that no reasoning occurred.
    blocks = [b for b in response.content if getattr(b, "type", None) == "thinking"]
    chars = sum(len(getattr(b, "thinking", "") or "") for b in blocks)
    details = getattr(response.usage, "output_tokens_details", None)
    return text, reason if text.strip() else "error", {
        "thinking_blocks": len(blocks),
        "thinking_chars": chars if (chars or not blocks) else None,
        "reasoning_tokens": getattr(details, "thinking_tokens", None),
        "reasoning_text": None,   # this adapter does not store Anthropic thinking text
    }


# SHARED: Calls OpenAI, Google and xAI through one API shape, and learns which token setting each
# model accepts. For an empty reply, this copy returns an error with no text; the sibling project
# returns a joke placeholder.
async def _call_openai_compat(
    config: Config,
    model: ModelConfig,
    system_prompt: str,
    user_message: str,
    max_tokens: int,
    budget: Budget | None = None,
) -> tuple[str, str, dict]:
    client_key = (model.provider, model.base_url, config.api_key_for(model.provider))
    if budget is not None:
        client_key += ("metered",)
    client = _CLIENTS.get(client_key)
    if client is None:
        kwargs: dict = {
            "api_key": config.api_key_for(model.provider),
            "timeout": REQUEST_TIMEOUT_S,
            "max_retries": 0 if budget else MAX_RETRIES,
        }
        if model.base_url:
            kwargs["base_url"] = model.base_url
        client = _CLIENTS[client_key] = openai.AsyncOpenAI(**kwargs)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

    # Newer OpenAI models reject max_tokens and require max_completion_tokens;
    # the OpenAI-compatible endpoints (Google, xAI) still implement the older
    # name. The SDK accepts both, so this can only be discovered from the
    # model's own 400 — try the widely-supported name and switch on that
    # specific rejection, remembering the answer per model.
    param_key = (model.provider, model.base_url, model.model_id)
    names = ([_TOKEN_PARAM[param_key]] if param_key in _TOKEN_PARAM
             else ["max_tokens", "max_completion_tokens"])
    response = None
    for i, param in enumerate(names):
        if i and budget is not None:
            budget.reserve()  # additional parameter negotiation request
        try:
            response = await client.chat.completions.create(
                model=model.model_id, messages=messages, **{param: max_tokens}
            )
            _TOKEN_PARAM[param_key] = param
            break
        except openai.BadRequestError as e:
            last = i == len(names) - 1
            if last or "max_completion_tokens" not in str(e):
                raise
            log.info("%s rejects max_tokens; using max_completion_tokens", model.name)
    choice = response.choices[0]
    text = choice.message.content or ""
    reason = choice.finish_reason or ("unknown" if budget else "stop")

    # Preserve optional vendor metadata without treating missing values as zero
    # or assuming that different providers measure the same thing.
    msg = choice.message
    cot = getattr(msg, "reasoning_content", None)
    if cot is None and getattr(msg, "model_extra", None):
        cot = msg.model_extra.get("reasoning_content") or msg.model_extra.get("reasoning")
    details = getattr(response.usage, "completion_tokens_details", None)
    extra = {
        "reasoning_tokens": getattr(details, "reasoning_tokens", None),
        "reasoning_text": cot or None,
    }

    if not text.strip():
        log.warning("%s returned no visible text (finish_reason=%s)", model.name, reason)
        return "", "error", extra
    return text, reason, extra
